// Scope & sequence: course pages, vertical alignment, themes across
// departments, the timeline and connections. As the classic page
// (curriculum.js); its styles are app.css's.

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { api } from "../../lib/api";
import { useStored } from "../../lib/state";
import { remember } from "../../shell/Find";
import { Asked } from "../../ui/asked";
import { Button, Loading, Notice, PageHead, Select, plural } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { toast } from "../../ui/toast";
import { CoursePage } from "./Course";
import { Lists, Progress } from "./Lead";
import { Align, Across, Graph, Timeline } from "./Views";
import { GuideMenu, PageGuides, type Guide } from "../../shell/guides";
import { CurCtx, Pill, TypeBar, TypeLegend, courseHref, editable, gradeLabel, listKey, pageState, useCur } from "./shared";
import "./curriculum.css";
import { appName } from "../../lib/boot";

const VIEWS: [string, string][] = [["map", "Overview"], ["align", "Vertical alignment"], ["across", "Across departments"], ["timeline", "Timeline"], ["graph", "Connections"]];

export default function Curriculum() {
  const [year, setYear] = useStored("cu-year", "");
  const key = listKey(year);
  const q = useQuery<any>({ queryKey: [key], placeholderData: keepPreviousData, staleTime: 60_000 });
  const { view = "map", "*": rest = "" } = useParams();
  const loc = useLocation();
  const nav = useNavigate();
  useEffect(() => { document.title = `Scope & sequence · ${appName()}`; remember("Scope & sequence"); }, []);
  // Links from before: #course/KEY, #align/Science, #timeline.
  useEffect(() => { const h = loc.hash.slice(1); if (h) nav(`/curriculum/${h}`, { replace: true }); }, [loc.hash, nav]);
  const data = useMemo(() => (q.data ? { ...q.data, allCourses: q.data.courses, courses: q.data.courses.filter((c: any) => !c.hidden) } : null), [q.data]);
  if (q.isPending) return <><PageHead kicker="Scope & sequence" title="Scope & sequence" /><Loading label="Loading scope & sequence…" /></>;
  if (q.error && !data) return <><PageHead kicker="Scope & sequence" title="Scope & sequence" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const arg = decodeURIComponent(rest);
  const tabs = VIEWS.concat(data.me.lead ? [["progress", "Progress and documents"], ["lists", "Shared lists"]] : []);
  const cur = view === "course" ? "map" : view === "themes" ? "across" : (tabs.find((t) => t[0] === view) || tabs[0])[0];
  const yearPick = data.years.length > 1 ? <Select auto aria-label="School year" value={data.year} onChange={setYear} options={data.years.map((y: string) => [y, `${y}${y === data.current_year ? " (this year)" : ""}`] as [string, string])} /> : null;
  const actions = <><GuideMenu />{yearPick}{data.me.settings ? <a className="u-btn quiet" href="/settings/curriculum">Settings</a> : null}</>;
  const nav2 = <nav className="u-tabs" aria-label="Scope & sequence">{tabs.map(([k, t]) => <Link key={k} to={`/curriculum/${k}`} aria-current={k === cur ? "page" : undefined}>{t}</Link>)}</nav>;
  let body: React.ReactNode;
  if (view === "course" && arg) body = <CoursePage key={`${data.year}:${arg}`} courseKey={arg} />;
  else if (cur === "align") body = <Align arg={arg} />;
  else if (cur === "across") body = <Across arg={arg} />;
  else if (cur === "timeline") body = <Timeline arg={arg} />;
  else if (cur === "graph") body = <Graph arg={arg} />;
  else if (cur === "progress" && data.me.lead) body = <Progress />;
  else if (cur === "lists" && data.me.lead) body = <Lists arg={arg} />;
  else body = <Overview />;
  return (
    <CurCtx.Provider value={{ data, key }}>
      <PageGuides key={data.year} guides={curriculumGuides(data)} />
      <PageHead kicker={cur === "map" ? undefined : "Scope & sequence"} title={cur === "map" ? "Scope & sequence" : tabs.find((t) => t[0] === cur)![1]} actions={actions} />
      {nav2}
      <div className={q.isPlaceholderData ? "cmap cu-body cu-busy" : "cmap cu-body"}>{body}</div>
    </CurCtx.Provider>
  );
}

export function Tile({ c }: { c: any }) {
  const { data } = useCur();
  return (
    <Link className={c.mine ? "tile mine" : "tile"} to={courseHref(c.key)}>
      <span className="tile-top"><span className="tile-code">{c.code || (c.source === "manual" ? "Not in Canvas" : "")}</span>{c.mine ? <span className="tile-mine">Yours</span> : null}</span>
      <span className="tile-name">{c.name}</span>
      {c.grades ? <span className="tile-grades">{gradeLabel(c.grades)}</span> : null}
      {typeof c.earlier === "string" ? <span className="tile-grades">From {c.earlier.replace("-", "\u2011")}</span> : null}
      <Pill state={pageState(data, c)} />
      {c.source === "manual" ? null : <span className="tile-ev">{c.summatives.length ? <TypeBar c={c} /> : <span className="u-muted">No summatives in Canvas yet</span>}</span>}
    </Link>
  );
}

function Overview() {
  const { data } = useCur();
  const courses = data.courses;
  const states = courses.map((c: any) => pageState(data, c).key);
  const started = states.filter((s: string) => s !== "none").length, ready = states.filter((s: string) => s === "ready").length, reviewed = states.filter((s: string) => s === "reviewed").length;
  const yours = courses.filter((c: any) => c.mine);
  const toReview = data.me.lead && editable(data) ? courses.filter((c: any) => pageState(data, c).key === "ready" && !c.page.private) : [];
  const items = [];
  if (yours.length) {
    const open = yours.filter((c: any) => !["ready", "reviewed"].includes(pageState(data, c).key)).length;
    items.push({ key: "yours", title: "Write your courses' pages", sub: open ? `${plural(open, "course")} not marked ready yet` : "all marked ready", done: !open, body: <div className="tiles">{yours.map((c: any) => <Tile key={c.key} c={c} />)}</div> });
  }
  if (toReview.length) items.push({ key: "review", title: "Review pages marked ready", sub: plural(toReview.length, "course"), body: <div className="tiles">{toReview.map((c: any) => <Tile key={c.key} c={c} />)}</div> });
  return (
    <>
      <p className="lede"><strong>{plural(courses.length, "course")}</strong> in <strong>{plural(data.departments.length, "department")}</strong>. {plural(started, "course")}{started === 1 ? " has" : " have"} a unit plan started{[ready ? `${ready} ready for review` : "", reviewed ? `${reviewed} reviewed` : ""].filter(Boolean).map((x) => `, ${x}`).join("")}.</p>
      {!editable(data) ? <p className="note-bar">{data.year} is kept as a record and can't be changed.</p> : null}
      {data.refreshed?.skipped?.length ? <Notice tone="error">Canvas wouldn't show {data.refreshed.skipped.join(", ")}.</Notice> : null}
      {!courses.length ? <div className="sheet empty-state"><h2>No courses yet</h2><p>Courses appear here once their teachers open Scope & sequence, or when a Canvas admin opens it to read every course at once.</p></div> : <>
        {items.length && editable(data) ? <Asked lede="Every course is below." items={items} />
          : yours.length ? <section className="sheet yours"><h2 className="sheet-h">Your courses</h2><div className="tiles">{yours.map((c: any) => <Tile key={c.key} c={c} />)}</div></section> : null}
        <div className="map-head"><h2>All courses</h2><TypeLegend /></div>
        {data.departments.map((dept: string) => {
          const dc = courses.filter((c: any) => c.department === dept);
          if (!dc.length) return null;
          return (
            <section key={dept} className="sheet dept">
              <div className="dept-head"><h3>{dept}</h3><span className="u-muted">{dc.filter((c: any) => pageState(data, c).key !== "none").length} of {plural(dc.length, "course")} started</span><Link to={`/curriculum/align/${encodeURIComponent(dept)}`}>Vertical alignment</Link></div>
              <div className="tiles">{dc.map((c: any) => <Tile key={c.key} c={c} />)}</div>
            </section>
          );
        })}
        {editable(data) && (data.me.lead || (data.me.keys || []).length) ? <Earlier /> : null}
        <p className="fine">Summatives are Canvas assignments marked (S) or in a summative group. Their type comes from keyword rules on the title, and teachers can correct it on the course page.</p>
      </>}
    </>
  );
}

// A course not running this school year can still be added, from its Canvas course in an earlier year.
function Earlier() {
  const { data, key } = useCur();
  const qc = useQueryClient();
  const nav = useNavigate();
  const confirm = useConfirm();
  const [open, setOpen] = useState(false);
  const [term, setTerm] = useState("");
  const [debounced, setDebounced] = useState("");
  const [busy, setBusy] = useState<number | null>(null);
  useEffect(() => { const t = setTimeout(() => setDebounced(term.trim()), 350); return () => clearTimeout(t); }, [term]);
  const q = useQuery<any>({ queryKey: [`/api/curriculum/earlier?q=${encodeURIComponent(debounced)}`], enabled: open });
  return (
    <details className="sheet pad earlier" open={open} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary className="sheet-h">Add a course from an earlier year</summary>
      <p className="u-muted">For a course that isn't running this year, like one taught every other year. Its summatives come from that year's Canvas course, and its Canvas teachers can write its page here.{data.me.lead ? " Leads can add any course; teachers can add their own." : ""}</p>
      <div className="search"><input type="search" placeholder={data.me.lead ? "Search Canvas by course name or code" : "Search your earlier courses"} aria-label="Search earlier courses" value={term} onChange={(e) => setTerm(e.target.value)} /></div>
      {!open ? null : q.isPending ? <Loading label="Reading Canvas…" /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : q.data.courses.length ? (
        <ul className="plain earlier-list">{q.data.courses.map((c: any) => (
          <li key={c.id} className="earlier-row">
            <div><strong>{c.name}</strong><span className="u-muted"> {[c.code, c.term, c.year, c.teachers.join(", ")].filter(Boolean).join(", ")}</span></div>
            <Button variant={c.added ? "quiet" : "default"} busy={busy === c.id && (c.added ? "Removing…" : "Reading its summatives…")} onClick={async () => {
              if (c.added) {
                if (!(await confirm({ title: `Remove ${c.name} from ${data.year}?`, body: "A page already written for it is kept.", yes: "Remove it", no: "Keep it" }))) return;
                setBusy(c.id);
                try { await api("/api/curriculum/earlier/remove", { canvas_id: c.id }); await qc.invalidateQueries({ queryKey: [key] }); qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/curriculum/earlier") }); toast("Removed."); }
                catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(null); }
                return;
              }
              setBusy(c.id);
              try { const r = await api<any>("/api/curriculum/earlier", { canvas_id: c.id, q: term.trim() }); await qc.invalidateQueries({ queryKey: [key] }); nav(courseHref(r.key)); }
              catch (e) { toast((e as Error).message, { kind: "error" }); setBusy(null); }
            }}>{c.added ? `Remove from ${data.year}` : `Add to ${data.year}`}</Button>
          </li>
        ))}</ul>
      ) : <p className="u-muted">{debounced ? "No earlier course matches." : "No earlier courses found."}</p>}
    </details>
  );
}

// For teachers writing their course page (the first time, while it's this year's), and for anyone exploring.
function curriculumGuides(data: any): Guide[] {
  const first = data.courses.find((c: any) => c.mine && c.can_edit);
  const writing = (data.me.keys || []).length > 0 && editable(data) && !!first;
  return [
    { id: "cmap-write", title: "Write your course's page", auto: writing, steps: [
      { title: "Your courses come first", text: `Scope & sequence keeps each course's unit plan. Your own courses are at the top of the overview, each with how far its page has got.${first ? ` Open ${first.name} to start.` : ""}`,
        go: "/curriculum", goText: "Go to the overview", done: () => location.pathname.startsWith("/curriculum/course/"), target: first ? first.name : undefined },
      { title: "Start writing", text: "Choose Write this course's page (or Edit). If you taught it last year, you can start from last year's units.", target: /^(Write this course's page|Edit)$/, done: () => !!document.querySelector(".unit-editors") },
      { title: "Units from Canvas, if you use modules", text: "If your Canvas course is organized by unit, Start units from Canvas modules turns each module into a unit, with its summatives as examples and the documents linked in it attached. Otherwise add units by hand.", target: "Start units from Canvas modules" },
      { title: "Write each unit", text: "Open a unit: a title, about how many class sessions, a few sentences, and its essential questions. Then check the skills it really develops, each with one sentence on how it shows up.", target: ".unit-edit > summary" },
      { title: "Attach its documents", text: "Choose from documents linked in Canvas: the handouts, slides and folders already in your course, grouped by module. Or paste any link.", target: "Choose from documents linked in Canvas" },
      { title: "Save, then mark it ready", text: "Save as often as you like: while it's a draft only your department and the curriculum leads see it. When it's done, tick Ready for review and save; the leads review it next.", target: ".ready-box" },
    ] },
    { id: "cmap-explore", title: "Explore the curriculum", steps: [
      { title: "Vertical alignment", text: "Pick a department and a list (skills, themes) to see where each item shows up across its courses, and how the department assesses.", go: "/curriculum/align", target: "Vertical alignment" },
      { title: "Timeline", text: "Every summative on its due date. Rows by grade show which weeks are busiest for students; rows by course show each unit's span.", go: "/curriculum/timeline", target: "Timeline" },
      { title: "Connections", text: "Start from a course, a skill or a document and see what it's tied to. Click anything to explore from there; the list beside the picture says why each connection is there.", go: "/curriculum/graph", target: "Connections" },
    ] },
  ];
}
