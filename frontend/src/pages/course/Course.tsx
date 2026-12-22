// A course, inside Canvas: its students (each opens beside the list with
// every grade and comment), grading, missing work, blind spots, report card
// readiness, the setup checklist and AI disclosures. The same as the classic
// page (app.js); the choices (view, section or tag, kind of work, period)
// are in the address, so Refresh and Back keep them.

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import { api } from "../../lib/api";
import { boot, appName } from "../../lib/boot";
import { Button, Loading, Notice, PageHead, Select, cx } from "../../ui/basics";
import { usePanel, WithPanel } from "../../ui/panel";
import { CourseCtx, type CourseData } from "./data";
import { Blind, Grading, Missing, Reports } from "./Views";
import { StudentPanel, Students } from "./Students";
import { Disclosures, Setup, useSetup } from "./Extras";
import "./course.css";

const TABS: [string, string][] = [["setup", "Setup"], ["students", "Students"], ["grading", "Grading"], ["missing", "Missing work"], ["blind", "Blind spots"], ["reports", "Gradebook check"], ["disclosures", "AI disclosures"]];
const OWN_DATA = ["setup", "disclosures"];

export default function Course() {
  const { id = "", tab } = useParams();
  const [sp, setSp] = useSearchParams();
  const loc = useLocation();
  const nav = useNavigate();
  const qc = useQueryClient();
  const extra = (boot() as any).course || {};
  const [panel, , close] = usePanel();
  const group = sp.get("group") || "all", tag = sp.get("tag") || "all", period = sp.get("period") || "", rp = sp.get("readiness_period") || "";
  const params = new URLSearchParams({ group, tag });
  if (period) params.set("period", period);
  if (rp) params.set("readiness_period", rp);
  const key = `/api/courses/${encodeURIComponent(id)}/insights?${params}`;
  const q = useQuery<CourseData>({ queryKey: [key], placeholderData: keepPreviousData, staleTime: 110_000, refetchOnWindowFocus: false });
  const [refreshing, setRefreshing] = useState(false);
  const setup = useSetup(id);
  const focused = useRef(false);
  // Links from before (#disclosures) and the setup checklist asking for attention.
  useEffect(() => {
    if (tab) return;
    const h = loc.hash.slice(1);
    const to = h === "disclosures" ? "disclosures" : setup.data?.on && setup.data.focus && !focused.current ? "setup" : null;
    if (to) { focused.current = true; nav({ pathname: `/courses/${id}/${to}`, search: loc.search }, { replace: true }); }
  }, [tab, loc.hash, setup.data, id, nav, loc.search]);
  const cur = tab && TABS.some((t) => t[0] === tab) ? tab : "students";
  useEffect(() => { document.title = `${q.data?.course.name || extra.title || "Course"} · ${appName()}`; }, [q.data, extra.title]);

  const d = q.data;
  const set = (k: string, v: string) => setSp((p) => { const n = new URLSearchParams(p); if (v && v !== "all") n.set(k, v); else n.delete(k); return n; });
  const ctx = useMemo(() => d ? {
    id, d, tz: d.school?.timezone, tag: d.selected.tag, group: d.selected.group, setGroup: (k: string) => set("group", k),
    date: (iso?: string) => (iso ? new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: d.school?.timezone }) : ""),
    sg: (a: number, s?: number) => /^https?:\/\//i.test(d.canvas_url || "") ? `${d.canvas_url}/courses/${encodeURIComponent(id)}/gradebook/speed_grader?assignment_id=${encodeURIComponent(a)}${s ? `&student_id=${encodeURIComponent(s)}` : ""}` : null,
  } : null, [d, id]); // eslint-disable-line react-hooks/exhaustive-deps

  const refresh = async () => {
    setRefreshing(true);
    try { qc.setQueryData([key], await api(key + "&refresh=1")); } catch { /* shown by the query */ } finally { setRefreshing(false); }
    qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).includes(`/courses/${id}/`) || String(x.queryKey[0]).startsWith(`/api/course-setup/${id}`) });
  };
  const shownTabs = TABS.filter(([k]) => (k !== "setup" || setup.data?.on) && (k !== "disclosures" || extra.disclosures_on));
  const tabLabel = (k: string, t: string) => k === "setup" && setup.data ? `Setup${setup.data.done < setup.data.total ? ` (${setup.data.total - setup.data.done} left)` : " ✓"}` : t;
  const inFrame = typeof window !== "undefined" && window.self !== window.top;
  const tabLink = (k: string) => ({ pathname: `/courses/${id}/${k}`, search: sp.toString() ? `?${new URLSearchParams([...sp].filter(([x]) => x !== "panel"))}` : "" });

  return (
    <WithPanel panel={panel?.startsWith("student:") && ctx ? <CourseCtx.Provider value={ctx}><StudentPanel key={panel} id={Number(panel.slice(8))} onClose={close} /></CourseCtx.Provider> : null}>
      <PageHead kicker={`${boot().school} ${appName()}`} title={d?.course.name || extra.title || "Course"} actions={<>
        {d && d.groups.length > 1 && !OWN_DATA.includes(cur) ? <GroupPicker d={d} value={group} onChange={(k) => set("group", k)} /> : null}
        {d ? <span className="u-fine" aria-live="polite">{refreshing ? "Refreshing…" : `Updated ${new Date(d.generated_at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", timeZone: d.school?.timezone })}`}</span> : null}
        <Button onClick={refresh} busy={refreshing && "Refreshing…"} title="Read this course from Canvas again">Refresh</Button>
        {!inFrame && extra.canvas_url ? <a className="u-btn quiet" href={extra.canvas_url}>Back to Canvas</a> : null}
      </>} />
      <nav className="u-tabs" aria-label="Views">
        {shownTabs.map(([k, t]) => <Link key={k} to={tabLink(k)} aria-current={k === cur ? "page" : undefined}>{tabLabel(k, t)}</Link>)}
      </nav>
      {d && !OWN_DATA.includes(cur) && (d.tags.length > 1 || (d.periods || []).length > 1) ? (
        <div className="co-show" role="group" aria-label="Show assignments">
          {(d.periods || []).length > 1 ? <Select auto value={d.selected.period || "all"} onChange={(v) => set("period", v)} aria-label="Grading period"
            options={d.periods!.map((p) => [p.key, p.label + (p.current ? " (now)" : "")] as [string, string])} /> : null}
          <span className="u-fine">Show</span>
          {d.tags.map((t, i) => (
            <Fragment key={t.key}>
              {t.type === "group" && d.tags[i - 1] && d.tags[i - 1].type !== "group" ? <span className="co-gap" aria-hidden="true" /> : null}
              <button type="button" className="u-chip" aria-pressed={d.selected.tag === t.key} onClick={() => set("tag", t.key)}>
                {t.type === "kind" ? <span className={`kind kind-${t.key.slice(5)}`} aria-hidden="true">{t.key.slice(5)}</span> : null}{t.label} <span className="u-fine">{t.count}</span>
              </button>
            </Fragment>
          ))}
        </div>
      ) : null}
      {OWN_DATA.includes(cur) ? (cur === "setup" ? <Setup id={id} q={setup} /> : <Disclosures id={id} />)
        : q.isPending ? <Loading label="Reading this course from Canvas…" />
        : q.error && !d ? <Notice tone="error">{(q.error as Error).message || "Insights couldn't load this course. Choose Refresh to try again."}</Notice>
        : ctx ? (
          <CourseCtx.Provider value={ctx}>
            <div className={cx(q.isFetching && q.isPlaceholderData && "co-busy")}>
              {cur === "grading" ? <Grading /> : cur === "missing" ? <Missing /> : cur === "blind" ? <Blind /> : cur === "reports" ? <Reports onPeriod={(v) => set("readiness_period", v)} /> : <Students />}
            </div>
          </CourseCtx.Provider>
        ) : null}
      <p className="u-fine co-foot">Read from Canvas with your own account. Insights keeps the course in memory for two minutes so filters are quick, and writes nothing down about students (Setup keeps only its checklist ticks; AI disclosures keep what students wrote in them). Refresh reads Canvas again.</p>
    </WithPanel>
  );
}

/** Sections and differentiation tags, searchable (a school can have many tags). */
function GroupPicker({ d, value, onChange }: { d: CourseData; value: string; onChange: (k: string) => void }) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const label = (k: string) => { const g = d.groups.find((x) => x.key === k); return g ? (g.short && g.set ? `${g.short} (${g.set})` : g.short || g.label) : "All students"; };
  const t = q.trim().toLowerCase();
  const groups = d.groups.filter((g) => g.type !== "all" && (!t || g.label.toLowerCase().includes(t)));
  const items = [...(!t ? [d.groups[0]] : []), ...groups.filter((g) => g.type === "section"), ...groups.filter((g) => g.type === "tag")];
  const pick = (k: string) => { onChange(k); setOpen(false); setQ(""); };
  return (
    <div className="co-picker">
      <label className="u-label" htmlFor="coGroup">Students</label>
      <div className="co-combo">
        <input id="coGroup" className="u-input" role="combobox" aria-expanded={open} aria-controls="coGroupList" aria-autocomplete="list" autoComplete="off" spellCheck={false}
          aria-activedescendant={open && active >= 0 ? `coG${active}` : undefined}
          placeholder={value === "all" ? "All students, type to search" : "Type to search"} value={open ? q : value === "all" ? "" : label(value)}
          onFocus={() => { setOpen(true); setQ(""); setActive(-1); }} onBlur={() => setTimeout(() => setOpen(false), 120)}
          onChange={(e) => { setQ(e.target.value); setActive(0); }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") { e.preventDefault(); setOpen(true); setActive(Math.min(active + 1, items.length - 1)); }
            else if (e.key === "ArrowUp") { e.preventDefault(); setActive(Math.max(active - 1, 0)); }
            else if (e.key === "Enter") { e.preventDefault(); if (items[active]) pick(items[active].key); }
            else if (e.key === "Escape") { setOpen(false); (e.target as HTMLInputElement).blur(); }
          }} />
        {value !== "all" ? <button type="button" className="co-clear" aria-label="Show all students" onClick={() => onChange("all")}>×</button> : null}
        {open ? (
          <ul id="coGroupList" className="co-list" role="listbox" aria-label="Sections and differentiation tags">
            {items.map((g, i) => {
              const head = i === 0 || items[i - 1].type !== g.type ? (g.type === "section" ? "Sections" : g.type === "tag" ? `Differentiation tags (${groups.filter((x) => x.type === "tag").length})` : null) : null;
              return [head ? <li key={"h" + g.type} className="co-list-head" role="presentation">{head}</li> : null,
                <li key={g.key} id={`coG${i}`} role="option" aria-selected={g.key === value} className={cx("co-opt", i === active && "active")}
                  onMouseDown={(e) => { e.preventDefault(); pick(g.key); }}>
                  <span>{g.type === "all" ? "All students" : g.short || g.label}{g.set ? <span className="u-fine"> {g.set}</span> : null}</span><span className="u-fine">{g.students}</span>
                </li>];
            })}
            {!items.length ? <li className="co-list-head" role="presentation">No sections or tags match “{q.trim()}”.</li> : null}
          </ul>
        ) : null}
      </div>
    </div>
  );
}
