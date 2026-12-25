// Settings: day-to-day school settings, changed without a redeploy. Each
// area has its own address (/settings/requests); each part saves itself as
// it's changed. As the classic page (settings.js), whose styles (app.css's
// .settings rules) are reused.

import { useQuery } from "@tanstack/react-query";
import { useEffect, useLayoutEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { remember } from "../../shell/Find";
import { Loading, Notice, PageHead } from "../../ui/basics";
import { AdminsArea, Former, GettingStarted, type AdminPart } from "./Admin";
import { CounselingArea, CurriculumArea, DisclosuresArea, EapArea, ExpectedArea, EvalsArea, PlannerArea, RequestsArea, RoleArea, SupportArea } from "./Areas";
import { KEY, PeopleBlock, SetCtx, slug, useSet as useSet2, when } from "./kit";
import "./settings.css";
import { appName } from "../../lib/boot";

export default function Settings() {
  const q = useQuery<any>({ queryKey: [KEY], staleTime: Infinity, refetchOnWindowFocus: false });
  const { area: areaKey, anchor } = useParams();
  const loc = useLocation();
  const nav = useNavigate();
  useEffect(() => { document.title = `Settings · ${appName()}`; remember("Settings"); }, []);
  // Links from before: /settings#planner, /settings#curriculum/sec-...
  useEffect(() => { const h = loc.hash.slice(1); if (h) nav(`/settings/${h}`, { replace: true }); }, [loc.hash, nav]);
  // Links from before the admins' settings were split into pages: /settings/admins/sec-logo-and-color.
  useEffect(() => { if (areaKey === "admins" && anchor && MOVED[anchor]) nav(`/settings/${MOVED[anchor]}/${anchor}`, { replace: true }); }, [areaKey, anchor, nav]);
  useLayoutEffect(() => {
    if (!anchor) return;
    const t = document.getElementById(anchor);
    if (t) { t.scrollIntoView({ block: "start" }); t.classList.add("flash"); setTimeout(() => t.classList.remove("flash"), 1600); }
  }, [anchor, areaKey, q.isSuccess]);
  if (q.isPending) return <><PageHead title="Settings" /><Loading /></>;
  if (q.error) return <><PageHead title="Settings" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const data = q.data;
  const areas = withAdminPages(data.areas);
  const area = areas.find((a: any) => a.key === areaKey) || areas[0];
  const real = area.real || area.key;
  return (
    <SetCtx.Provider value={{ data }}>
      <PageHead kicker="Settings" title={area.label} />
      <AreaPicker areas={areas} current={area.key} />
      <div className="settings set-body">
        {data.admin && !data.admins_listed ? <p className="status error" role="alert">Every Canvas admin, including custom admin roles such as Advisor, can change these settings and choose people. <Link to="/settings/admins">Name the Insights admins</Link> to limit it to them.</p> : null}
        <div className="u-split left">
          <aside className="u-split-aside sticky"><AreaList areas={areas} current={area.key} /></aside>
          <div className="set-main u-form-measure" id="set-main">
            <Search areas={areas} />
            {area.key === "admins" ? <GettingStarted /> : null}
            {area.key === "former" ? <Former /> : area.key === "activity" ? <AllHistory open /> : <AreaBody key={area.key} area={area} />}
            {!area.real || area.key === "admins" ? <Editors key={`e:${area.key}`} area={area} /> : null}
            {!area.real || area.key === "admins" ? <History areaKey={real} /> : null}
          </div>
        </div>
      </div>
    </SetCtx.Provider>
  );
}

// The Insights admins' settings, split into pages: each is a page of the admins area (it saves to it).
const ADMIN_PAGES: [string, string][] = [["school", "Your school"], ["features", "What Insights does"], ["messages", "Messages and links"],
  ["access", "Who handles what"], ["former", "Former students"], ["activity", "Everything that changed"]];
const MOVED: Record<string, string> = {
  "sec-about-your-school": "school", "sec-dates-on-the-year-ribbon": "school", "sec-logo-and-color": "school", "sec-the-new-look": "school",
  "sec-what-insights-does-here": "features", "sec-docket": "features", "sec-student-records": "features", "sec-veracross-connection": "features",
  "sec-messages-and-emails": "messages", "sec-slack": "messages", "sec-links-to-pages": "messages",
  "people-attendance": "access", "people-canvas_tools": "access", "people-transitions": "access",
  former: "former", "sec-activity": "activity",
};
function withAdminPages(areas: any[]): any[] {
  const admins = areas.find((a) => a.key === "admins");
  if (!admins) return areas;
  const pages = ADMIN_PAGES.map(([key, label]) => ({ ...admins, key, label, real: "admins" }));
  return [...areas.map((a) => (a.key === "admins" ? { ...a, label: "Getting started and admins", real: "admins" } : a)), ...pages];
}

// The areas, grouped by the same jobs as the menus. Areas not listed here go under "Other".
const AREA_GROUPS: [string, string[]][] = [
  ["Insights", ["admins", ...ADMIN_PAGES.map(([k]) => k)]],
  ["Support", ["requests", "support", "recovery", "eap", "counseling"]],
  ["Courses", ["curriculum", "evals", "disclosures", "expected"]],
  ["Records", ["planner", "scheduler", "rosters"]],
];

function groupedAreas(areas: any[]): [string, any[]][] {
  const byKey = Object.fromEntries(areas.map((a) => [a.key, a]));
  const listed = new Set(AREA_GROUPS.flatMap(([, keys]) => keys));
  const out: [string, any[]][] = AREA_GROUPS.map(([g, keys]) => [g, keys.map((k) => byKey[k]).filter(Boolean)]);
  const rest = areas.filter((a) => !listed.has(a.key));
  if (rest.length) out.push(["Other", rest]);
  return out.filter(([, list]) => list.length);
}

/** Wide screens: every area in the left column, the open one showing its parts. */
function AreaList({ areas, current }: { areas: any[]; current: string }) {
  return (
    <nav className="set-areas" aria-label="Settings">
      {groupedAreas(areas).map(([g, list]) => (
        <div key={g} className="set-areas-group">
          <p className="set-areas-h">{g}</p>
          <ul>{list.map((a) => <li key={a.key}>
            <Link to={`/settings/${a.key}`} aria-current={a.key === current ? "page" : undefined}>{a.label}</Link>
            {a.key === current ? <Toc key={a.key} areaKey={a.key} skip={a.label} /> : null}
          </li>)}</ul>
        </div>
      ))}
    </nav>
  );
}

/** Narrow screens: one dropdown instead of the column. */
function AreaPicker({ areas, current }: { areas: any[]; current: string }) {
  const nav = useNavigate();
  return (
    <label className="set-area-pick">
      <span className="visually-hidden">Settings area</span>
      <select value={current} onChange={(e) => nav(`/settings/${e.target.value}`)}>
        {groupedAreas(areas).map(([g, list]) => <optgroup key={g} label={g}>{list.map((a) => <option key={a.key} value={a.key}>{a.label}</option>)}</optgroup>)}
      </select>
    </label>
  );
}

function AreaBody({ area }: { area: any }) {
  if (area.real === "admins") return <AdminsArea area={{ ...area, key: "admins" }} part={area.key as AdminPart} />;
  switch (area.key) {
    case "requests": return <RequestsArea area={area} />;
    case "support": return <SupportArea area={area} />;
    case "planner": return <PlannerArea area={area} />;
    case "evals": return <EvalsArea />;
    case "eap": return <EapArea area={area} />;
    case "counseling": return <CounselingArea area={area} />;
    case "disclosures": return <DisclosuresArea area={area} />;
    case "expected": return <ExpectedArea area={area} />;
    case "recovery": return <RoleArea title="Work recovery" hint="Coordinators start work recovery plans for a student after a long absence or a mid-year transfer, see every plan, and nudge teachers who haven't filled in their part." href="/recovery" text="Open work recovery" />;
    case "rosters": return <RoleArea title="Courses & rosters" hint="Checks Canvas's courses, sections and class lists against Blackbaud. Nothing changes until someone ticks a change and applies it; removing a student only makes their enrollment inactive, and a run can be undone. Connecting Blackbaud, and the school's choices, are on the Blackbaud page's Setup." href="/blackbaud" text="Open Blackbaud" />;
    case "scheduler": return <RoleArea title="Scheduler" hint="Builds next year's master schedule from students' course requests: approved 4-year plans, a list exported from the school's information system, or requests typed in. Sections, teachers, students and rooms are placed together, and the result exports as files the information system imports." href="/scheduler" text="Open the scheduler" />;
    default: return <CurriculumArea area={area} />;
  }
}

const EDITOR_NAMES: Record<string, string> = { requests: "Requests settings", support: "Student support settings", curriculum: "Scope & sequence's shared lists, and every course page",
  evals: "nothing here on their own: only the people below see course evaluation responses", recovery: "every work recovery plan", counseling: "every student's college counseling page",
  disclosures: "the AI use disclosure form's wording and the morning reminder",
  expected: "What's expected: whether teachers and students have it, the school's instruction words and the words that get a second look",
  planner: "the planner's requirements and course list, record transfer credit, PE and service hours, and change how a course counts. They can also see every plan" };

function editorsFor(area: any): [string, string] {
  switch (area.key) {
    case "admins": return ["Insights admins", `Insights admins name the people for every other area here, change every setting, see every student's requests and run school-wide reads from Canvas. Once anyone is named, a Canvas admin role on its own (such as Advisor) isn't enough.${(area.owners || []).length ? "" : " Keep at least one."}`];
    case "recovery": return ["Coordinators", "Coordinators start work recovery plans, see every plan and remind teachers. Insights admins can too. Teachers see only their own students' plans; students see their own."];
    case "eap": return ["Academic support team", "Only these people (for example the Academic Dean and the Director of Student Support) start plans, see every plan and the team's notes, and log contact with families. Insights admins can too. Advisors read their advisees' plans; teachers see a plan only when asked for input."];
    case "scheduler": return ["Schedulers", "The people who build next year's master schedule (often the Academic Dean). They set up blocks, rooms, teachers and courses, bring in students' requests, build schedules and export them for the school's information system. Insights admins can too. Nobody else sees the scheduler."];
    case "rosters": return ["Courses & rosters", "The people who keep Canvas's courses and class lists in step with Blackbaud (often the registrar or whoever uploads courses to Canvas now). They compare Canvas with Blackbaud, choose which changes to make, and make them with their own Canvas sign-in, which needs a Canvas admin role. Insights admins can too."];
    case "counseling": return ["Counselors", "Counselors see every student's college counseling page: questionnaire answers, college lists and recommendation letters. Insights admins can too."];
    case "evals": return ["Reviewers", "Reviewers see every response, choose when results go to each teacher, can reveal a student's name (logged), and change the questions for future terms. Canvas admins choose them, but don't see responses unless they're named here."];
    default: return ["Who can change these", `Insights admins can always change ${EDITOR_NAMES[area.key]}. These people can too.${area.key === "curriculum" ? " They're the curriculum leads." : ""}`];
  }
}

function Editors({ area }: { area: any }) {
  const [title, hint] = editorsFor(area);
  return <PeopleBlock k={area.key} title={title} hint={hint} current={area.editors || []} />;
}

function History({ areaKey }: { areaKey: string }) {
  const { data } = useSet2();
  const lists = ({ planner: ["advisors"], requests: ["absence_viewers", "booking_viewers"] } as Record<string, string[]>)[areaKey] || [];
  const rows = (data.history || []).filter((h: any) => h.area === areaKey || lists.includes(h.area)).slice(0, 15);
  if (!rows.length) return null;
  return <details className="sheet pad history"><summary>Recent changes</summary>
    <ul className="plain">{rows.map((h: any, i: number) => <li key={i}><span className="when">{when(h.at)}</span> {h.by}: {h.what}</li>)}</ul></details>;
}

function AllHistory({ open }: { open?: boolean }) {
  const { data } = useSet2();
  const [t, setT] = useState("");
  const rows = data.history || [];
  if (!rows.length) return null;
  const label: Record<string, string> = Object.fromEntries(data.areas.map((a: any) => [a.key, a.label]));
  const shown = rows.filter((h: any) => !t || `${h.by} ${h.what} ${label[h.area] || h.area}`.toLowerCase().includes(t.toLowerCase())).slice(0, 200);
  return <details className="sheet pad history" id="sec-activity" open={open || undefined}><summary>Everything that changed ({rows.length})</summary>
    <input type="search" placeholder="Find a change, a person or an area" aria-label="Find a change" data-filter="" value={t} onChange={(e) => setT(e.target.value)} />
    <ul className="plain">{shown.map((h: any, i: number) => <li key={i}><span className="when">{when(h.at)}</span> <strong>{h.by || "Insights"}</strong>: {h.what} <span className="kind-tag">{label[h.area] || h.area}</span></li>)}</ul></details>;
}


/** This area's parts, beside them on wide screens; the one in view is marked. */
function Toc({ areaKey, skip }: { areaKey: string; skip?: string }) {
  const [parts, setParts] = useState<{ id: string; title: string }[]>([]);
  const [current, setCurrent] = useState("");
  useEffect(() => {
    const main = document.getElementById("set-main");
    if (!main) return;
    const read = () => setParts([...main.querySelectorAll<HTMLElement>(":scope > section[id], :scope > details[id]")]
      .map((el) => ({ id: el.id, title: (el.querySelector("h2, summary")?.textContent || "").trim() })).filter((x) => x.title));
    read();
    const mo = new MutationObserver(read);
    mo.observe(main, { childList: true });
    const io = new IntersectionObserver((entries) => {
      const seen = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
      if (seen) setCurrent((seen.target as HTMLElement).id);
    }, { rootMargin: "-80px 0px -60% 0px" });
    const watch = () => main.querySelectorAll(":scope > section[id], :scope > details[id]").forEach((el) => io.observe(el));
    watch();
    const mo2 = new MutationObserver(watch);
    mo2.observe(main, { childList: true });
    return () => { mo.disconnect(); mo2.disconnect(); io.disconnect(); };
  }, [areaKey]);
  return (
    <nav className="u-toc" aria-label="On this page">
      {parts.filter((p) => p.title !== skip).map((p) => <a key={p.id} href={`/settings/${areaKey}/${p.id}`} aria-current={p.id === current ? "true" : undefined} onClick={(e) => {
        e.preventDefault(); document.getElementById(p.id)?.scrollIntoView({ behavior: "smooth", block: "start" }); history.replaceState(null, "", `/settings/${areaKey}/${p.id}`);
      }}>{p.title}</a>)}
    </nav>
  );
}

// Search every area's settings, by the titles and help of each part.
const INDEX: Record<string, [string, string][]> = {
  requests: [["Test accommodations", "sittings extended time minutes students ask summative"], ["Accommodations from differentiation tags", "tags canvas counts as"],
    ["Test times", "start times booking notice gap minutes note"], ["Planned absences", "reasons absence lookahead days"], ["Records", "deleted keep days"],
    ["people-absence_viewers|Can see every planned absence", "attendance learning support"], ["people-booking_viewers|Can see every accommodation booking", "learning support"]],
  support: [["Flags in Student support and course views", "low grade summative missing late recent window decline"], ["Differentiation tags", "active courses skip pattern advisory"],
    ["sec-advanced-how-insights-reads-assignment-titles|Advanced: how Insights reads assignment titles", "summative formative pattern regular expression section label block"]],
  curriculum: [["Departments from course codes", "pattern course code department other"]],
  planner: [["4-year planner", "graduation requirements course list service PE"], ["people-advisors|Advisors", "approve plans notes"], ["advisees|Advisees", "advisor paste import blackbaud advisory"], ["What advisors see", "every student's plan"]],
  eap: [["Academic support (EAP)", "extra accountability procedures cutoff teachers see plans"]],
  counseling: [["College counseling", "questionnaires college lists letters notes grades scoir naviance feedback"]],
  disclosures: [["AI use disclosures", "form wording reminder speedgrader students"]],
  expected: [["What's expected", "assignment card how long how much enough pragmatics literal switch"], ["Instruction words", "glossary annotate summarize meaning"],
    ["Words that get a second look", "everything thoroughly literal nudge"], ["Tags that mean clear, explicit directions", "differentiation accommodations"]],
  evals: [["Course evaluations", "reviewers responses questions terms"]],
  admins: [["start|Getting started", "steps setup"], ["Setup check", "canvas storage nightly job"]],
  features: [["What Insights does here", "features switch off menu"], ["Docket", "tasks projects team board todo asana jira"], ["Student records", "blackbaud veracross sis"]],
  school: [["About your school", "name time zone menu label school year month"], ["Dates on the year ribbon", "breaks exams events terms weeks calendar holidays"], ["Logo and color", "brand colour upload logo"], ["The new look", "classic look"]],
  messages: [["Messages and emails", "students messages calendar invites summary email digest reminders"], ["Slack", "slack messages notifications bot token workspace"], ["Links to pages", "copy link canvas link"]],
  former: [["former|Former students", "graduated left delete download records still current"]],
  access: [["people-attendance|Attendance alerts", "dean absences tardies"], ["people-canvas_tools|Canvas tools", "earlier courses check-up"], ["people-transitions|Arrivals and exits", "registrar joining leaving"]],
  activity: [["sec-activity|Everything that changed", "history"]],
};

function Search({ areas }: { areas: any[] }) {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const entries = areas.flatMap((a: any) => [
    { area: a.key, areaLabel: a.label, id: "", title: a.label, text: a.label.toLowerCase() },
    ...(INDEX[a.key] || []).map(([t, words]) => { const [id, title] = t.includes("|") ? t.split("|") : [slug(t), t]; return { area: a.key, areaLabel: a.label, id, title, text: `${title} ${words}`.toLowerCase() }; }),
    ...(a.real && a.key !== "admins" ? [] : [{ area: a.key, areaLabel: a.label, id: `people-${a.key}`, title: editorsFor(a)[0], text: editorsFor(a).join(" ").toLowerCase() }]),
  ]);
  const t = q.trim().toLowerCase();
  const words = t.split(/\s+/);
  const hits = t.length < 2 ? [] : entries.filter((x: any) => words.every((w) => x.text.includes(w)))
    .sort((a: any, b: any) => (Number(b.title.toLowerCase().includes(t)) - Number(a.title.toLowerCase().includes(t))) || (Number(!!b.id) - Number(!!a.id))).slice(0, 10);
  const go = (x: any) => { setQ(""); nav(`/settings/${x.area}${x.id ? `/${x.id}` : ""}`); };
  return (
    <div className="set-search">
      <input type="search" className="set-search-in" data-filter="" placeholder="Search settings: a setting, a list of people, a word…" aria-label="Search settings" autoComplete="off" value={q}
        onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Escape") setQ(""); if (e.key === "Enter" && hits[0]) go(hits[0]); }} />
      {t.length >= 2 ? <ul className="plain set-search-list">{hits.length ? hits.map((x: any) => <li key={`${x.area}:${x.id}`}>
        <a href={`/settings/${x.area}${x.id ? `/${x.id}` : ""}`} onClick={(e) => { e.preventDefault(); go(x); }}><span className="muted">{x.areaLabel}{x.id ? ", " : ""}</span>{x.id ? x.title : ""}</a>
      </li>) : <li className="muted">Nothing matches.</li>}</ul> : null}
    </div>
  );
}
