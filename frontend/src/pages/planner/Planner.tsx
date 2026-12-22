// 4-year planner: what a student has taken, is taking and plans to take,
// against the graduation requirements. Students plan; advisors approve;
// sample plans show a family what the years could look like. As the classic
// page (planner.js), whose look it keeps.

import { Who } from "../../ui/mark";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { api } from "../../lib/api";
import { useStored, useUnsavedGuard } from "../../lib/state";
import { remember } from "../../shell/Find";
import { Asked, FullHeading } from "../../ui/asked";
import { Button, Labelled, Loading, Notice, PageHead, Select, Sheet, TextInput, cx, plural } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import { Ahead } from "./Ahead";
import { PlanView } from "./Plan";
import { LIST, fmt, when } from "./util";
import "./planner-classic.css";
import "./planner.css";
import { appName } from "../../lib/boot";

export default function Planner() {
  const q = useQuery<any>({ queryKey: [LIST], staleTime: 60_000 });
  const { tab = "", id } = useParams();
  const loc = useLocation();
  const nav = useNavigate();
  useEffect(() => { remember("4-year plan"); }, []);
  // Links from before: #student/123, #samples, #setup.
  useEffect(() => { const h = loc.hash.slice(1); if (h) nav(`/planner/${h}`, { replace: true }); }, [loc.hash, nav]);
  const wrap = (x: React.ReactNode) => <div className="pl-page"><div className="planner">{x}</div></div>;
  if (q.isPending) return wrap(<><PageHead kicker="4-year plan" title="4-year plan" /><Loading /></>);
  if (q.error) return wrap(<><PageHead kicker="4-year plan" title="4-year plan" /><Notice tone="error">{(q.error as Error).message}</Notice></>);
  const base = q.data;
  const me = base.me;
  const tabs: [string, string][] = [];
  if (base.plan) tabs.push(["mine", "My plan"]);
  if (me.advisor) tabs.push(["students", "Students"], ["samples", "Sample plans"]);
  if (me.editor) tabs.push(["ahead", "Looking ahead"], ["setup", "Setup"]);
  const cur = tab === "student" ? (id?.startsWith("-") ? "samples" : "students") : (tabs.find((t) => t[0] === tab) || tabs[0] || [""])[0];
  const nav2 = tabs.length > 1 ? <nav className="u-tabs" aria-label="4-year plan">{tabs.map(([k, t]) => <Link key={k} to={`/planner/${k}`} aria-current={k === cur ? "page" : undefined}>{t}</Link>)}</nav> : null;
  if (tab === "student" && id && me.advisor) return wrap(<PlanView key={id} base={base} id={id} tabs={nav2} />);
  if (cur === "students") return wrap(<Students base={base} tabs={nav2} />);
  if (cur === "samples") return wrap(<Samples base={base} tabs={nav2} />);
  if (cur === "ahead") return wrap(<Ahead tabs={nav2} school={base.school} />);
  if (cur === "setup") return wrap(<Setup key={JSON.stringify(base.rules).length + base.requirements.length} base={base} tabs={nav2} />);
  if (base.plan) return wrap(<PlanView base={base} id={String(base.plan.student.id)} tabs={nav2} />);
  return wrap(<><PageHead kicker="4-year plan" title="4-year plan" />{nav2}<p className="u-muted">{me.student
    ? "There's nothing to show yet. Your plan starts from your courses in Canvas; if you've just joined, check back once you're in your classes."
    : "4-year plans are for students and their advisors. A Canvas admin can name advisors on the Settings page."}</p></>);
}

// --- Advisors: every student --------------------------------------------------------

const TESTS: Record<string, (r: any, mine: Set<number>) => boolean> = {
  mine: (r, m) => m.has(r.id), all: () => true, waiting: (r) => r.awaiting.length > 0,
  seniors: (r) => r.senior && !r.on_track, noplan: (r) => r.next_status === "none",
};

function Pill({ r }: { r: any }) {
  if (r.awaiting.length) return <span className="pill waiting">Waiting for you: {r.awaiting.join(", ")}</span>;
  if (r.senior && !r.on_track) return <span className="pill bad" title={r.gap_names.join(", ")}>Senior, not covered: {r.gap_names.join(", ")}</span>;
  if (r.next_status === "changes") return <span className="pill gap">Changes asked for {r.next_year}</span>;
  if (r.next_status === "none") return <span className="pill none">No plan for {r.next_year}</span>;
  if (r.next_status === "approved") return <span className="pill ok">{r.on_track ? "Approved, covered" : "Approved"}</span>;
  if (r.next_status === "draft") return <span className="pill none">Draft for {r.next_year}</span>;
  return r.on_track ? <span className="pill ok">Covered</span> : <span className="pill gap">Not covered: {r.gap_names.join(", ")}</span>;
}

function MiniBar({ t }: { t: any }) {
  const total = Math.max(t.required, t.earned + t.current + t.planned) || 1;
  return <span className="mini" aria-hidden="true">{(["earned", "current", "planned"] as const).map((k) => <span key={k} className={`seg ${k}`} style={{ width: `${(t[k] / total) * 100}%` }} />)}</span>;
}

function Students({ base, tabs }: { base: any; tabs: React.ReactNode }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const nav = useNavigate();
  const q = useQuery<any>({ queryKey: ["/api/planner/students"] });
  const [show, setShow] = useStored("pl-show", "");
  const [cls, setCls] = useStored("pl-cls", "");
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [busy, setBusy] = useState("");
  const d = q.data;
  const mine = useMemo(() => new Set<number>(d?.mine || []), [d]);
  useEffect(() => { document.title = `4-year plans · ${appName()}`; }, []);
  const actions = base.me.admin ? <Button busy={busy === "read" && "Reading every student… (a minute or two)"} onClick={async () => {
    setBusy("read");
    try {
      const out = await api<any>("/api/planner/refresh", {});
      toast(`Read ${out.students} current students${out.not_current ? ` (left out ${out.not_current} not in an active course)` : ""}.${out.skipped.length ? ` Couldn't read: ${out.skipped.join(", ")}.` : ""}`);
      qc.invalidateQueries({ queryKey: ["/api/planner/students"] });
    } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  }}>Read every student from Canvas</Button> : null;
  const head = <><PageHead kicker={base.school || "4-year plan"} title="4-year plans" actions={actions} />{tabs}</>;
  if (q.isPending) return <>{head}<Loading label="Loading students…" /></>;
  if (q.error) return <>{head}<Notice tone="error">{(q.error as Error).message}</Notice></>;
  const roster = d.students;
  const view = show || (mine.size ? "mine" : "all");
  const classes = [...new Set(roster.map((r: any) => r.class_of).filter(Boolean))].sort() as number[];
  const rows = roster.filter((r: any) => (TESTS[view] || TESTS.all)(r, mine) && (!cls || String(r.class_of) === cls));
  const pickable = (r: any) => r.awaiting.length > 0 && r.id !== base.me.id;
  const shownIds = new Set(rows.map((r: any) => r.id));
  const live = [...picked].filter((x) => shownIds.has(x));
  const n = rows.filter((r: any) => live.includes(r.id)).reduce((a: number, r: any) => a + r.awaiting.length, 0);
  const canBulk = !!base.me.advisor;
  const sentToMe = roster.filter((r: any) => mine.has(r.id) && r.awaiting.length);
  const chip = (k: string, t: string) => <button key={k} type="button" className="u-chip" aria-pressed={view === k} onClick={() => setShow(k)}>{t} <span className="u-fine">{roster.filter((r: any) => TESTS[k](r, mine)).length}</span></button>;
  return (
    <>
      {head}
      {sentToMe.length ? <>
        <Asked lede="Plans your advisees sent you to approve. Every student is listed below."
          items={sentToMe.map((r: any) => ({ key: String(r.id), title: r.name, sub: `${r.class_of ? `Class of ${r.class_of}, ` : ""}${r.awaiting.join(" and ")}`,
            body: <Button size="small" variant="primary" onClick={() => nav(`/planner/student/${r.id}`)}>Look over and approve</Button> }))} />
        <FullHeading>Every student</FullHeading>
      </> : null}
      <p className="u-muted u-small">{rows.length === roster.length ? plural(roster.length, "current student") : `${rows.length} of ${plural(roster.length, "current student")}`} (in at least one active course).{d.not_current ? ` Not listed: ${plural(d.not_current, "student")} who ${d.not_current === 1 ? "isn't" : "aren't"} in an active course (graduated or left).` : ""}</p>
      <Sheet flush>
        <div className="u-table-tools pl-tools">
          <div className="u-chips" role="group" aria-label="Show">{mine.size ? chip("mine", "My advisees") : null}{chip("all", "All current")}{chip("waiting", "Waiting for approval")}{chip("seniors", "Seniors not covered")}{chip("noplan", "No plan for next year")}</div>
          {classes.length > 1 ? <Select auto aria-label="Class year" value={cls} onChange={setCls} options={[["", "Every class"], ...classes.map((c) => [String(c), `Class of ${c}`] as [string, string])]} /> : null}
          {canBulk && n ? <Button variant="primary" busy={busy === "approve" && "Approving…"} onClick={async () => {
            const plans = rows.filter((r: any) => live.includes(r.id)).flatMap((r: any) => r.awaiting.map((y: string) => ({ student_id: r.id, year: y })));
            if (!(await confirm({ title: `Approve ${plural(plans.length, "plan")}?`, body: "Students see that they're approved.", yes: "Approve", no: "Not yet" }))) return;
            setBusy("approve");
            try {
              const out = await api<any>("/api/planner/plans/approve", { plans });
              setPicked(new Set());
              toast(`Approved ${plural(out.approved.length, "plan")}${out.skipped.length ? `; ${out.skipped.length} skipped (already decided, or not yours)` : ""}.`);
              await qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/planner") });
            } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
          }}>Approve {plural(n, "plan")}</Button> : null}
        </div>
        <DataTable id="pl-roster" rows={rows} rowKey={(r: any) => String(r.id)} onOpen={(r: any) => nav(`/planner/student/${r.id}`)} noun={["student", "students"]}
          findText={(r: any) => `${r.name} ${r.advisor || ""}`} findLabel="Find a student"
          empty={roster.length ? "No students match." : base.me.admin ? "No plans yet. Use “Read every student from Canvas”, or students' plans appear when they open them." : "No plans yet. Students' plans appear here once they open them, or a Canvas admin reads every student from Canvas."}
          columns={[
            ...(canBulk ? [{ key: "pick", label: "Approve", render: (r: any) => pickable(r) ? <input type="checkbox" aria-label={`Select ${r.name || "student"}'s plan to approve`} checked={picked.has(r.id)} onClick={(e) => e.stopPropagation()}
              onChange={(e) => { const s = new Set(picked); if (e.target.checked) s.add(r.id); else s.delete(r.id); setPicked(s); }} /> : null }] : []),
            { key: "n", label: "Student", rowHeader: true, sort: (r: any) => r.name || "", render: (r: any) => <Who name={r.name || ""}><Link to={`/planner/student/${r.id}`} onClick={(e) => e.stopPropagation()}><Hl>{r.name || `Student ${r.id}`}</Hl></Link></Who> },
            { key: "c", label: "Class", num: true, sort: (r: any) => r.class_of || 0, render: (r: any) => r.class_of || "" },
            { key: "cr", label: "Credits earned", sort: (r: any) => r.totals.earned, render: (r: any) => <div className="credits-cell"><MiniBar t={r.totals} /><span className="num">{fmt(r.totals.earned)} of {fmt(r.totals.required)}{r.totals.current ? `, ${fmt(r.totals.current)} now` : ""}</span></div> },
            { key: "s", label: "Service", num: true, sort: (r: any) => r.service.done, render: (r: any) => `${fmt(r.service.done)} of ${fmt(r.service.needed)} h` },
            { key: "w", label: "Where it stands", sort: (r: any) => (r.awaiting.length ? 0 : r.senior && !r.on_track ? 1 : r.on_track ? 3 : 2), render: (r: any) => <><Pill r={r} />{r.advisor && !mine.has(r.id) ? <span className="u-muted adv-name"> <Hl>{r.advisor}</Hl></span> : null}</> },
          ]} />
      </Sheet>
    </>
  );
}

// --- Sample plans ---------------------------------------------------------------------

function Samples({ base, tabs }: { base: any; tabs: React.ReactNode }) {
  const q = useQuery<any>({ queryKey: ["/api/planner/samples"] });
  const nav = useNavigate();
  const year = Number((base.this_year || "").slice(0, 4)) || new Date().getFullYear();
  // Joining in grade g next school year means graduating in June of year + 2 + (12 - g).
  const classFor = (g: number) => String(year + 2 + (12 - g));
  const [name, setName] = useState("");
  const [entered, setEntered] = useState("10");
  const [cls, setCls] = useState(classFor(10));
  const [busy, setBusy] = useState(false);
  useEffect(() => { document.title = `Sample plans · ${appName()}`; }, []);
  return (
    <>
      <PageHead kicker={base.school || "4-year plan"} title="Sample plans" />
      {tabs}
      <p className="u-muted">A sample plan isn't anyone's. Use one to show a family what the years could look like: record courses taken elsewhere as transfer credit, then plan each year. Every advisor can see them. Name them by situation rather than by family, and delete them when you're done.</p>
      <Sheet title="New sample plan">
        <div className="u-row" style={{ alignItems: "flex-end" }}>
          <Labelled label="Name">{(i) => <TextInput id={i} maxLength={120} placeholder="Transfer into 10th grade, Spanish 2" value={name} onChange={setName} style={{ width: 320 }} />}</Labelled>
          <Labelled label="Joins in">{(i) => <Select id={i} value={entered} onChange={(v) => { setEntered(v); setCls(classFor(Number(v))); }} options={[9, 10, 11, 12].map((g) => [String(g), `Grade ${g}`] as [string, string])} />}</Labelled>
          <Labelled label="Class of">{(i) => <TextInput id={i} type="number" min={2000} max={2100} value={cls} onChange={setCls} style={{ width: 110 }} />}</Labelled>
          <Button variant="primary" busy={busy && "Making…"} onClick={async () => {
            setBusy(true);
            try { const out = await api<any>("/api/planner/samples", { name, class_of: cls, entered_grade: entered }); nav(`/planner/student/${out.id}`); }
            catch (e) { toast((e as Error).message, { kind: "error" }); setBusy(false); }
          }}>Make sample plan</Button>
        </div>
      </Sheet>
      <Sheet title="Sample plans">
        {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : q.data.samples.length ? (
          <ul className="pl-plain samples">{q.data.samples.map((r: any) => <li key={r.id}><Link to={`/planner/student/${r.id}`}>{r.name}</Link>
            <span className="u-muted"> Class of {r.class_of}, joins in grade {r.entered_grade}{r.by ? `, ${r.by}` : ""}{r.changed_at ? `, changed ${when(r.changed_at)}` : ""}</span></li>)}</ul>
        ) : <p className="u-muted">No sample plans yet.</p>}
      </Sheet>
    </>
  );
}

// --- Setup ---------------------------------------------------------------------------

function Setup({ base, tabs }: { base: any; tabs: React.ReactNode }) {
  const qc = useQueryClient();
  const [reqs, setReqs] = useState<any[]>(() => base.requirements.map((r: any) => ({ ...r })));
  const [rules, setRules] = useState<any>(() => ({ ...base.rules, subjects: (base.rules.subjects || []).map((x: any) => ({ ...x })) }));
  const [cat, setCat] = useState<any[]>(() => (base.own_catalog || []).map((c: any) => ({ code: c.code, name: c.name, subject: c.subject, credits: c.credits, lab: !!c.lab, level: c.level || "", note: c.note || "", offered: c.offered !== false, before_entry: !!c.before_entry, after: (c.after || []).join(", "), provider: c.provider || "" })));
  const [goa, setGoa] = useState("");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  useUnsavedGuard(dirty);
  useEffect(() => { document.title = `Planner setup · ${appName()}`; }, []);
  const editList = <T,>(list: T[], put: (l: T[]) => void) => ({
    set: (i: number, patch: Partial<T>) => { put(list.map((x, n) => (n === i ? { ...x, ...patch } : x))); setDirty(true); },
    remove: (i: number) => { put(list.filter((_, n) => n !== i)); setDirty(true); },
  });
  const R = editList(reqs, setReqs), C = editList(cat, setCat);
  const S = editList<any>(rules.subjects, (l) => setRules({ ...rules, subjects: l }));
  const reqOpts = reqs.map((r) => <option key={r.id || r.name} value={r.id || ""}>{r.name}</option>);
  const addGoa = () => {
    const byName = (s: string) => reqs.find((r) => r.name.toLowerCase() === s.toLowerCase() || (r.id || "") === s.toLowerCase());
    const added: any[] = [];
    goa.split("\n").map((l) => l.trim()).filter(Boolean).forEach((line) => {
      const cells = line.split(/\t|,/).map((x) => x.trim()).filter(Boolean);
      const nm = cells[0], req = cells[1] && byName(cells[1]), credit = Number(cells[2] || cells[1]) || 0.5;
      const code = `GOA-${nm.toUpperCase().replace(/[^A-Z0-9]+/g, "").slice(0, 12)}`;
      if (cat.some((c) => c.code === code) || added.some((c) => c.code === code)) return;
      added.push({ code, name: nm, subject: req ? req.id : "electives", credits: credit, lab: false, level: "", note: "Global Online Academy", offered: true, before_entry: false, after: "", provider: "goa" });
    });
    setCat([...cat, ...added]); setDirty(true); setGoa("");
    toast(`${plural(added.length, "GOA course")} added. Save changes to keep them.`);
  };
  return (
    <>
      <PageHead kicker={base.school || "4-year plan"} title="Planner setup" />
      {tabs}
      <Sheet title="Graduation requirements" hint="Credit beyond a requirement counts as electives. Language and science checks (level 3, lab credits) follow the course list's levels and lab marks. Requirements marked Academic core show first on every plan; the rest (art, PE, health…) show apart from them, with service hours.">
        <div className="list-rows">
          <div className="req-row head" aria-hidden="true"><span>Requirement</span><span>Credits</span><span>Note shown to students</span><span>Academic core</span><span /></div>
          {reqs.map((r, i) => (
            <div key={i} className="req-row">
              <input type="text" value={r.name} maxLength={80} aria-label="Requirement" onChange={(e) => R.set(i, { name: e.target.value })} />
              <input type="number" value={r.credits} step="0.5" min="0" aria-label={`Credits for ${r.name}`} onChange={(e) => R.set(i, { credits: e.target.value })} />
              <input type="text" value={r.note || ""} maxLength={200} aria-label={`Note for ${r.name}`} onChange={(e) => R.set(i, { note: e.target.value })} />
              <input type="checkbox" checked={!!r.core} aria-label={`${r.name || "This requirement"} is part of the academic core`} onChange={(e) => R.set(i, { core: e.target.checked })} />
              {r.id === "electives" ? <span /> : <Button variant="quiet" size="small" onClick={() => R.remove(i)}>Remove</Button>}
            </div>
          ))}
        </div>
        <Button onClick={() => { const l = reqs.slice(); l.splice(l.length - 1, 0, { name: "", credits: 1, note: "", core: false }); setReqs(l); setDirty(true); }}>Add a requirement</Button>
      </Sheet>
      <Sheet title="Hours and class years">
        <div className="u-stack">
        <div className="u-form-grid">
          <Labelled label="Service hours each year" hint="Counted for every year a student is enrolled.">{(i) => <TextInput id={i} type="number" value={String(rules.service_hours_per_year)} onChange={(v) => { setRules({ ...rules, service_hours_per_year: v }); setDirty(true); }} style={{ width: 110 }} />}</Labelled>
          <Labelled label="PE hours for half a credit" hint="Recorded PE hours become credit at this rate.">{(i) => <TextInput id={i} type="number" value={String(rules.pe_hours_per_half_credit)} onChange={(v) => { setRules({ ...rules, pe_hours_per_half_credit: v }); setDirty(true); }} style={{ width: 110 }} />}</Labelled>
        </div>
        <Labelled label="Class year from the school email" hint="A pattern whose part in brackets is the class year: (\d{2})@ reads 28 from name28@school.org." wide>{(i) => <TextInput id={i} className="mono" value={rules.class_year_pattern || ""} onChange={(v) => { setRules({ ...rules, class_year_pattern: v }); setDirty(true); }} style={{ maxWidth: 280 }} />}</Labelled>
        </div>
      </Sheet>
      <Sheet title="Subjects from course codes" hint="For courses read from Canvas that aren't on the course list: the first pattern that matches a course's code says what it counts toward. Anything that matches none is an elective. For a language, a digit in brackets is the level: ^L(\d).">
        <div className="list-rows">
          <div className="subj-row head" aria-hidden="true"><span>Code pattern</span><span>Counts toward</span><span>Lab</span><span /></div>
          {rules.subjects.map((x: any, i: number) => (
            <div key={i} className="subj-row">
              <input type="text" className="mono" value={x.pattern} maxLength={100} placeholder="e.g. ^M\d" aria-label="Course code pattern" onChange={(e) => S.set(i, { pattern: e.target.value })} />
              <select value={x.subject} aria-label="Counts toward" onChange={(e) => S.set(i, { subject: e.target.value })}>{reqOpts}</select>
              <input type="checkbox" checked={!!x.lab} aria-label="Lab science" onChange={(e) => S.set(i, { lab: e.target.checked })} />
              <Button variant="quiet" size="small" onClick={() => S.remove(i)}>Remove</Button>
            </div>
          ))}
        </div>
        <Button onClick={() => { setRules({ ...rules, subjects: [...rules.subjects, { pattern: "", subject: "electives", lab: false }] }); setDirty(true); }}>Add a pattern</Button>
      </Sheet>
      <Sheet className="full-width" title="Course list" hint="Students plan from this year's courses on Scope & sequence plus the courses here. Add courses that aren't in Canvas yet, set credits and lab marks, or untick Offered to hide one. “Comes after” shapes the next-year view: a course shows as a next step for students who've taken one of those codes. Without it, the number in the code is used (M300 follows M200). Tick “Before joining” for a course students take before they come (Algebra 1, say) that you don't give credit for.">
        <div className="list-rows">
          <div className={cx("cat-row head", base.goa && "with-goa")} aria-hidden="true">{["Code", "Name", "Counts toward", "Credits", "Lab", "Level", "Comes after", "Offered", "Before joining", ...(base.goa ? ["GOA"] : []), ""].map((h, i) => <span key={i}>{h}</span>)}</div>
          {cat.map((c, i) => (
            <div key={i} className={cx("cat-row", base.goa && "with-goa")}>
              <input type="text" value={c.code} maxLength={40} className="mono" aria-label="Code" onChange={(e) => C.set(i, { code: e.target.value })} />
              <input type="text" value={c.name} maxLength={160} aria-label="Name" onChange={(e) => C.set(i, { name: e.target.value })} />
              <select value={c.subject} aria-label="Counts toward" onChange={(e) => C.set(i, { subject: e.target.value })}>{reqOpts}</select>
              <input type="number" value={c.credits} step="0.25" min="0.25" aria-label="Credits" onChange={(e) => C.set(i, { credits: e.target.value })} />
              <input type="checkbox" checked={c.lab} aria-label="Lab science" onChange={(e) => C.set(i, { lab: e.target.checked })} />
              <input type="number" value={c.level} min="1" max="6" aria-label="Language level" onChange={(e) => C.set(i, { level: e.target.value })} />
              <input type="text" value={c.after} maxLength={200} className="mono" placeholder="M200" aria-label="Comes after these course codes" onChange={(e) => C.set(i, { after: e.target.value })} />
              <input type="checkbox" checked={c.offered} aria-label="Offered" onChange={(e) => C.set(i, { offered: e.target.checked })} />
              <input type="checkbox" checked={c.before_entry} aria-label="Taken before joining, without credit here" title="Taken before joining, without credit here" onChange={(e) => C.set(i, { before_entry: e.target.checked })} />
              {base.goa ? <input type="checkbox" checked={c.provider === "goa"} aria-label="A Global Online Academy course" onChange={(e) => C.set(i, { provider: e.target.checked ? "goa" : "" })} /> : null}
              <Button variant="quiet" size="small" onClick={() => C.remove(i)}>Remove</Button>
            </div>
          ))}
        </div>
        <Button onClick={() => { setCat([...cat, { code: "", name: "", subject: "electives", credits: 1, lab: false, level: "", note: "", offered: true, before_entry: false, after: "", provider: "" }]); setDirty(true); }}>Add a course</Button>
        {base.goa ? <details className="paste-box">
          <summary>Add Global Online Academy courses</summary>
          <p className="hint">Paste this year's GOA courses. Each becomes a course students can plan, marked GOA. Save changes afterwards.</p>
          <textarea className="u-input" rows={5} value={goa} onChange={(e) => setGoa(e.target.value)} aria-label="GOA courses, one per line"
            placeholder={"One GOA course per line: name, then what it counts toward and credits if not an elective worth ½.\nAstronomy, Science, 0.5\nMultivariable Calculus, Math, 1\nGlobal Health"} />
          <div className="u-row end"><Button disabled={!goa.trim()} onClick={addGoa}>Add to the list</Button></div>
        </details> : null}
      </Sheet>
      <div className="pl-save">{dirty ? <span className="u-muted u-small" role="status">Not saved yet.</span> : null}<Button variant="primary" disabled={!dirty} busy={busy && "Saving…"} onClick={async () => {
        setBusy(true);
        try { await api("/api/planner/config", { requirements: reqs, rules, catalog: cat }); setDirty(false); await qc.invalidateQueries({ queryKey: [LIST] }); toast("Saved."); }
        catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
      }}>Save changes</Button></div>
    </>
  );
}
