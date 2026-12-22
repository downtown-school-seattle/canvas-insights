// Scheduler: next year's master schedule, built from students' requests.
// The same parts as the classic page (scheduler.js), as real addresses
// (/scheduler/courses, /scheduler/run/<id>/grid), with details opening in a
// side panel and a build that can be adjusted by hand.

import { useEffect } from "react";
import { Link, Route, Routes, useLocation, useNavigate } from "react-router";
import { remember } from "../../shell/Find";
import { GuideMenu, useGuides, type Guide } from "../../shell/guides";
import { Button, Loading, Notice, PageHead, Select, Tag } from "../../ui/basics";
import { SchedProvider, useSched } from "./data";
import { Blocks } from "./Blocks";
import { Build, Run } from "./Build";
import { Compare, Merge, Versions } from "./Versions";
import { Courses } from "./Courses";
import { Export } from "./Export";
import { Overview } from "./Overview";
import { Rules } from "./Rules";
import { Students } from "./Students";
import { Teachers } from "./Teachers";
import "./scheduler.css";
import { appName } from "../../lib/boot";

export const TABS: [string, string][] = [["", "Overview"], ["blocks", "Blocks & rooms"], ["teachers", "Teachers"], ["courses", "Courses"],
  ["rules", "Rules & study hall"], ["students", "Students"], ["build", "Build"], ["export", "Export"], ["versions", "Versions"]];

export default function Scheduler() {
  return (
    <SchedProvider fallback={<><PageHead kicker="Scheduler" title="Loading the schedule…" /><Loading /></>}
      error={(e) => <><PageHead title="Scheduler" /><Notice tone="error">{e.message}</Notice></>}>
      <Legacy />
      <Frame />
    </SchedProvider>
  );
}

/** Links from before (/scheduler#courses) still land on the right view. */
function Legacy() {
  const loc = useLocation();
  const nav = useNavigate();
  useEffect(() => {
    const h = loc.hash.slice(1);
    if (!h || loc.pathname.replace(/\/$/, "") !== "/scheduler") return;
    const [top, a, b] = h.split("/");
    const to = top === "overview" ? "" : top === "student" ? `students${a ? `?panel=student:${a}` : ""}` : top === "course" || (top === "courses" && a) ? `courses?panel=course:${a}` : [top, a, b].filter(Boolean).join("/");
    nav({ pathname: "/scheduler/" + to.split("?")[0], search: (loc.search ? loc.search + "&" : "?") + (to.split("?")[1] || ""), hash: "" }, { replace: true });
  }, [loc, nav]);
  return null;
}

const GUIDES: Guide[] = [{ id: "scheduler-year", title: "Build next year's schedule", auto: true, steps: [
  { title: "Start the year", text: "Copy an earlier year's setup, or start from this year's courses in Insights. Everything can be changed afterwards, and every save is kept as a version.", go: "/scheduler", goText: "Go to the overview", target: /^(Copy an earlier year's setup|Start from|Build the schedule)/ },
  { title: "Blocks and rooms", text: "The blocks in your rotation (with A and B day names if you use them), and each room's seats and features, like a lab.", go: "/scheduler/blocks", target: "Add a block" },
  { title: "Teachers", text: "The most sections each teacher teaches, blocks they can't teach or would like free, and a home room. Open a teacher to change them beside the list.", go: "/scheduler/teachers", target: "Add a teacher" },
  { title: "Courses", text: "Sections (and up to how many), seats, who can teach each course, blocks it must or should meet in, and rooms it needs.", go: "/scheduler/courses", target: "Add a course" },
  { title: "Rules and study hall", text: "Courses that must never share a block, and who supervises study hall.", go: "/scheduler/rules", target: "Add a rule" },
  { title: "Students' requests", text: "Bring in 4-year plans turns each student's plan for the year into requests (approved ones by default). Add incoming students from a CSV, or by hand.", go: "/scheduler/students", target: /^Bring in 4-year plans/ },
  { title: "Build", text: "Build the schedule places sections, teachers, students and rooms together, meeting as many requests as it can. Each build is kept to compare, and can be adjusted by hand: drag sections between blocks, or students between sections.", go: "/scheduler/build", target: "Build the schedule" },
  { title: "Export", text: "Download the files your student information system imports: sections, enrollments, the master grid and course requests. Rename columns to match your import on this tab.", go: "/scheduler/export", target: "Download course requests" },
  { title: "Try ideas in a draft", text: "Make a draft to try a different arrangement without touching the main schedule, compare the two, and merge back what works.", go: "/scheduler/versions", target: "Make a draft" },
] }];

function Frame() {
  const { D, qs } = useSched();
  useGuides(GUIDES);
  const count = useCounts();
  const loc = useLocation();
  const sub = loc.pathname.replace(/^\/scheduler\/?/, "").split("/")[0];
  const tab = sub === "run" ? "build" : sub === "compare" || sub === "merge" ? "versions" : sub;
  const title = (TABS.find((t) => t[0] === tab) || TABS[0])[1];
  useEffect(() => { document.title = `${title === "Overview" ? "Scheduler" : title} · ${appName()}`; remember(title === "Overview" ? "Scheduler" : `Scheduler: ${title}`); }, [title]);
  return (
    <>
      <PageHead kicker={`Schedule for ${D.year}`} title={title === "Overview" ? "Scheduler" : title} actions={<><GuideMenu /><YearPicker /></>} />
      <DraftBar />
      <nav className="u-tabs" aria-label="Scheduler">
        {TABS.map(([k, t]) => (
          <Link key={k || "o"} to={"/scheduler" + (k ? "/" + k : "") + qs} aria-current={k === tab ? "page" : undefined}>
            {t}{count[k] ? <span className="u-count">{count[k]}</span> : null}
          </Link>
        ))}
      </nav>
      <Routes>
        <Route index element={<Overview />} />
        <Route path="blocks" element={<Blocks />} />
        <Route path="teachers" element={<Teachers />} />
        <Route path="courses" element={<Courses />} />
        <Route path="rules" element={<Rules />} />
        <Route path="students" element={<Students />} />
        <Route path="build" element={<Build />} />
        <Route path="run/:id/:view?" element={<Run />} />
        <Route path="export" element={<Export />} />
        <Route path="versions" element={<Versions />} />
        <Route path="compare/:a?/:b?" element={<Compare />} />
        <Route path="merge/:id" element={<Merge />} />
        <Route path="*" element={<Overview />} />
      </Routes>
    </>
  );
}

function useCounts(): Record<string, string> {
  const { D } = useSched();
  const s = D.setup;
  const stops = D.issues.filter((i) => i.level === "stop").length;
  return {
    teachers: s.teachers.length ? String(s.teachers.length) : "", courses: s.courses.length ? String(s.courses.length) : "",
    students: D.students.length ? String(D.students.length) : "", build: D.runs.length ? String(D.runs.length) : "",
    "": stops ? `${stops} to fix` : "",
  };
}

function YearPicker() {
  const { D, setWhere } = useSched();
  return (
    <label className="u-row u-small">Year
      <Select auto value={D.year} onChange={(y) => setWhere(y, "")} options={D.years.map((y) => [y, y] as const)} aria-label="School year" />
    </label>
  );
}

const STATUS: Record<string, string> = { open: "Open", merged: "Merged", set_aside: "Set aside" };

function DraftBar() {
  const { D, setWhere, qs } = useSched();
  const nav = useNavigate();
  if (!D.draft) return null;
  const d = D.draft;
  return (
    <div className={"sc-draftbar" + (d.status === "open" ? "" : " closed")} role="region" aria-label="Working in a draft">
      <Tag tone="mark">Draft</Tag>
      <strong>{d.name}</strong>
      <span className="u-muted u-small u-grow">{d.status === "open" ? "Changes here don't touch the main schedule." : `${STATUS[d.status]}: look, but it can't be changed. Reopen it on Versions.`}</span>
      <Button variant="quiet" size="small" onClick={() => nav(`/scheduler/compare/main/${encodeURIComponent("draft:" + d.id)}${qs}`)}>Compare with main</Button>
      {d.status === "open" ? <Button size="small" onClick={() => nav(`/scheduler/merge/${encodeURIComponent(d.id)}${qs}`)}>Merge into main…</Button> : null}
      <Button variant="quiet" size="small" onClick={() => setWhere(D.year, "")}>Back to the main schedule</Button>
    </div>
  );
}
