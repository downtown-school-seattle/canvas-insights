// Academic records: the graduation audit, next year's course requests, and
// academic standing. Grades come from Blackbaud lists, read when someone
// runs the audit or the standing lists, and are never kept by Insights.
// As the classic page (records.js).

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { api } from "../../lib/api";
import { useStored, useUnsavedGuard } from "../../lib/state";
import { remember } from "../../shell/Find";
import { Button, Check, Figure, Figures, Labelled, Loading, Notice, NumberInput, PageHead, Select, Sheet, TextArea, TextInput, cx, plural, Help } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { PanelSection, SidePanel, usePanel, WithPanel } from "../../ui/panel";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import "./records.css";
import { appName } from "../../lib/boot";

const LIST = "/api/records";
const VIEWS = [["audit", "Graduation audit"], ["requests", "Course requests"], ["standing", "Academic standing"], ["setup", "Setup"]] as const;
const WHAT: Record<string, string> = { email: "Student's email", name: "Student's name", first: "First name", last: "Last name", student_id: "Student ID",
  code: "Course code", course: "Course", grade: "Grade", credits: "Credits", term: "Term or grading period", year: "School year" };
const when = (iso?: string) => (iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "");

export default function Records() {
  const q = useQuery<any>({ queryKey: [LIST] });
  const { tab = "audit" } = useParams();
  const loc = useLocation();
  const nav = useNavigate();
  useEffect(() => { document.title = `Academic records · ${appName()}`; remember("Academic records"); }, []);
  useEffect(() => { const h = loc.hash.slice(1); if (h) nav(`/records/${h}`, { replace: true }); }, [loc.hash, nav]);
  const cur = VIEWS.find((v) => v[0] === tab)?.[0] || "audit";
  return (
    <>
      <PageHead kicker="Academic records" title={VIEWS.find((v) => v[0] === cur)![1]} />
      <nav className="u-tabs" aria-label="Academic records">{VIEWS.map(([k, t]) => <Link key={k} to={`/records/${k}`} aria-current={k === cur ? "page" : undefined}>{t}</Link>)}</nav>
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice>
        : cur === "requests" ? <Requests base={q.data} /> : cur === "standing" ? <Standing base={q.data} /> : cur === "setup" ? <Setup base={q.data} /> : <Audit base={q.data} />}
    </>
  );
}

function NeedsList({ base, which }: { base: any; which: "transcript" | "grades" }) {
  return base.config[which].list_id ? null : <Notice tone="warn">Choose the Blackbaud {which === "transcript" ? "transcript" : "grades"} list first, on <Link to="/records/setup">Setup</Link>.</Notice>;
}

// Results that aren't kept: they stay for this visit to the page, across tabs.
function useRun<T>(key: string) {
  const qc = useQueryClient();
  const data = qc.getQueryData<T>([key]);
  const [, bump] = useState(0);
  return [data, (v: T) => { qc.setQueryData([key], v); bump((n) => n + 1); }] as const;
}

// --- Graduation audit ---------------------------------------------------------------

function Audit({ base }: { base: any }) {
  const [audit, setAudit] = useRun<any>("records:audit");
  const [busy, setBusy] = useState(false);
  const [seniors, setSeniors] = useStored("rd-seniors", true);
  const [short, setShort] = useStored("rd-short", true);
  const [panel, open, close] = usePanel();
  const last = base.config.last_audit || {};
  const run = async () => {
    setBusy(true);
    try { setAudit(await api("/api/records/audit", {})); } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
  };
  const rows = audit ? audit.students.filter((s: any) => (!seniors || s.senior) && (!short || s.gaps.length)) : [];
  const sid = panel?.startsWith("audit:") ? panel.slice(6) : null;
  const picked = sid && audit ? audit.students.find((s: any) => String(s.id) === sid) : null;
  return (
    <WithPanel panel={picked ? <AuditPanel s={picked} onClose={close} /> : null}>
      <div className="u-stack">
        <p className="rd-lede"><Help text={`Every current student's 4-year plan counted with Blackbaud's transcript instead of Canvas enrollments: failed, withdrawn and no-credit courses stop counting, Blackbaud's credits are used, and credit Blackbaud has that Canvas doesn't is added.`} /></p>
        <NeedsList base={base} which="transcript" />
        <div className="u-row">
          <Button variant="primary" disabled={!base.config.transcript.list_id} busy={busy && "Reading the transcript list from Blackbaud…"} onClick={run}>{audit ? "Run it again" : "Run the audit"}</Button>
          {last.at && !audit ? <span className="u-muted u-small">Last run {when(last.at)} by {last.by}</span> : null}
        </div>
        {audit ? <>
          <Figures>
            <Figure value={audit.students.length} label="current students counted" />
            <Figure value={audit.students.filter((s: any) => s.senior && s.gaps.length).length} label="seniors short of a requirement" hot={audit.students.some((s: any) => s.senior && s.gaps.length)} />
            <Figure value={audit.students.filter((s: any) => s.gaps.length).length} label="students short of something" />
          </Figures>
          <Sheet flush title="Results" hint={`${audit.unmatched ? `${plural(audit.unmatched, "row")} in the list matched no student (by email, then name). ` : ""}Grades aren't kept: run it again for the latest.`}>
            <DataTable id="rd-audit" rows={rows} rowKey={(s: any) => String(s.id)} selected={sid} onOpen={(s: any) => open(`audit:${s.id}`)} noun={["student", "students"]} empty="No students match."
              findText={(s: any) => `${s.name} ${s.advisor} ${s.gaps.join(" ")}`} findLabel="Find a student, advisor or requirement"
              tools={<div className="u-chips" role="group" aria-label="Show">
                <button type="button" className="u-chip" aria-pressed={seniors} onClick={() => setSeniors(!seniors)}>Seniors only</button>
                <button type="button" className="u-chip" aria-pressed={short} onClick={() => setShort(!short)}>Short of a requirement</button></div>}
              columns={[
                { key: "n", label: "Student", rowHeader: true, sort: (s: any) => s.name, render: (s: any) => <Hl>{s.name}</Hl> },
                { key: "y", label: "Class of", sort: (s: any) => s.class_of || 0, render: (s: any) => s.class_of || "" },
                { key: "a", label: "Advisor", sort: (s: any) => s.advisor, render: (s: any) => <Hl>{s.advisor}</Hl> },
                { key: "g", label: "Short of", sort: (s: any) => s.gaps.length, render: (s: any) => s.gaps.length ? <span className="rd-hot">{s.gaps.join(", ")}</span> : <span className="u-muted">Nothing</span> },
                { key: "c", label: "What Blackbaud changed", render: (s: any) => s.notes.length ? <span className="u-small">{plural(s.notes.length, "change")}</span> : <span className="u-muted u-small">{s.rows ? "Nothing" : "Not in the list"}</span> },
              ]} />
          </Sheet>
        </> : null}
      </div>
    </WithPanel>
  );
}

function AuditPanel({ s, onClose }: { s: any; onClose: () => void }) {
  return (
    <SidePanel kicker={[s.class_of ? `Class of ${s.class_of}` : "", s.advisor ? `advisor ${s.advisor}` : ""].filter(Boolean).join(", ")} title={s.name} onClose={onClose}
      foot={<a className="u-btn" href={`/planner#student/${s.id}`}>Open their 4-year plan</a>}>
      <PanelSection title="Short of">{s.gaps.length ? <ul className="rd-list">{s.gaps.map((g: string) => <li key={g} className="rd-hot">{g}</li>)}</ul> : <p className="u-muted">Nothing: every requirement is met.</p>}</PanelSection>
      {s.planner_gaps.join() !== s.gaps.join() ? <PanelSection title="The plan alone shows">{s.planner_gaps.length ? s.planner_gaps.join(", ") : "Nothing short"}</PanelSection> : null}
      <PanelSection title="What Blackbaud changed">{s.notes.length ? <ul className="rd-list">{s.notes.map((n: string, i: number) => <li key={i}>{n}</li>)}</ul> : <p className="u-muted">{s.rows ? "Nothing." : "They aren't in the transcript list."}</p>}</PanelSection>
    </SidePanel>
  );
}

// --- Course requests ------------------------------------------------------------------

const REQ_LABEL: Record<string, string> = { none: "Not started", draft: "Started, not sent", submitted: "Sent to advisor", approved: "Approved", changes: "Changes asked for" };

function Requests({ base }: { base: any }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const q = useQuery<any>({ queryKey: ["/api/records/requests"] });
  const [w, setW] = useState<any>(null);
  const [busy, setBusy] = useState("");
  useEffect(() => { if (q.data && !w) setW({ year: q.data.window.year, opens: q.data.window.opens || "", closes: q.data.window.closes || "", note: q.data.window.note || "" }); }, [q.data, w]);
  if (q.isPending || !w) return <Loading />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const st = q.data;
  const notSent = st.students.filter((s: any) => !["submitted", "approved"].includes(s.status));
  void base;
  return (
    <div className="u-stack">
      <p className="rd-lede"><Help text={`Students request next year's courses by planning the year on their 4-year plan and sending it to their advisor. Set when requests are open: students see the deadline on their plan and Home.`} /></p>
      <Sheet tone="setup" title="The window" hint={st.open ? "Open now." : "Not open now."}>
        <div className="u-stack">
          <div className="u-form-grid">
            <Labelled label="Requests for">{(i) => <TextInput id={i} value={w.year} onChange={(v) => setW({ ...w, year: v })} />}</Labelled>
            <Labelled label="Due">{(i) => <TextInput id={i} type="date" value={w.closes} onChange={(v) => setW({ ...w, closes: v })} />}</Labelled>
            <Labelled label="Open from (optional)">{(i) => <TextInput id={i} type="date" value={w.opens} onChange={(v) => setW({ ...w, opens: v })} />}</Labelled>
          </div>
          <Labelled label="A note for students (optional)" wide>{(i) => <TextArea id={i} rows={2} value={w.note} onChange={(v) => setW({ ...w, note: v })} />}</Labelled>
          <div className="u-row end"><Button variant="primary" busy={busy === "save" && "Saving…"} onClick={async () => {
            setBusy("save");
            try { const out = await api<any>("/api/records/config", { requests: w }); qc.setQueryData([LIST], (b: any) => ({ ...b, config: out.config })); await qc.invalidateQueries({ queryKey: ["/api/records/requests"] }); toast("Saved."); }
            catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
          }}>Save the window</Button></div>
        </div>
      </Sheet>
      <Sheet title={`Where plans stand for ${st.year}`} hint="Current students. Approved plans go to the Scheduler with Bring in 4-year plans.">
        <div className="u-stack">
          <Figures>{Object.entries(REQ_LABEL).map(([k, t]) => <Figure key={k} value={st.counts[k] || 0} label={t} hot={k === "changes" && st.counts[k] > 0} />)}</Figures>
          <div className="u-row">
            <Button disabled={!notSent.length} busy={busy === "remind" && "Sending…"} onClick={async () => {
              if (!(await confirm({ title: `Send a Canvas message to ${plural(notSent.length, "student")}?`, body: `About their ${st.year} plan.`, yes: "Send it", no: "Not now" }))) return;
              setBusy("remind");
              try { const out = await api<any>("/api/records/requests/remind", {}); toast(`Sent ${out.sent}.`); } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
            }}>Remind the {plural(notSent.length, "student")} who haven't sent theirs</Button>
            <a className="u-btn quiet" href="/api/records/requests.csv" download>Download as CSV</a>
          </div>
        </div>
      </Sheet>
      {st.students.length ? (
        <Sheet flush title="Every student">
          <DataTable id="rd-requests" rows={st.students} rowKey={(s: any) => String(s.id)} noun={["student", "students"]} findText={(s: any) => `${s.name} ${s.advisor || ""}`} findLabel="Find a student or advisor"
            columns={[
              { key: "n", label: "Student", rowHeader: true, sort: (s: any) => s.name, render: (s: any) => <a href={`/planner#student/${s.id}`}><Hl>{s.name}</Hl></a> },
              { key: "s", label: "Where it stands", sort: (s: any) => Object.keys(REQ_LABEL).indexOf(s.status), render: (s: any) => <span className={cx(s.status === "changes" && "rd-hot", s.status === "approved" && "rd-ok")}>{REQ_LABEL[s.status] || s.status}</span> },
              { key: "a", label: "Advisor", sort: (s: any) => s.advisor || "", render: (s: any) => <Hl>{s.advisor || ""}</Hl> },
            ]} />
        </Sheet>
      ) : null}
    </div>
  );
}

// --- Academic standing ------------------------------------------------------------------

const NAMES: Record<string, string> = { high_honors: "High honors", honors: "Honors", probation: "Academic probation", watch: "Students to watch" };
const ruleText: Record<string, (r: any) => string> = {
  high_honors: (r) => `GPA ${r.min_gpa} or higher, no grade below ${r.lowest}`,
  honors: (r) => `GPA ${r.min_gpa} or higher, no grade below ${r.lowest}`,
  probation: (r) => [r.failing ? "a failing grade" : "", r.below_count ? `${r.below_count} or more grades below ${r.below}` : "", r.max_gpa ? `GPA below ${r.max_gpa}` : ""].filter(Boolean).join(", or "),
  watch: (r) => `${r.below_count || 1} or more grades below ${r.below}`,
};

function Standing({ base }: { base: any }) {
  const [standing, setStanding] = useRun<any>("records:standing");
  const [term, setTerm] = useState(standing?.term || "");
  const [busy, setBusy] = useState(false);
  const rules = base.config.standing;
  const run = async () => {
    setBusy(true);
    try { setStanding(await api("/api/records/standing", { term })); } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
  };
  const copy = async (rows: any[]) => { try { await navigator.clipboard.writeText(rows.map((r) => r.name).join("\n")); toast(`Copied ${plural(rows.length, "name")}.`); } catch { toast("Your browser blocked copying.", { kind: "error" }); } };
  return (
    <div className="u-stack">
      <p className="rd-lede">Honor roll, probation and students to watch for one grading period, from Blackbaud's grades and your school's rules (change them on <Link to="/records/setup">Setup</Link>).</p>
      <NeedsList base={base} which="grades" />
      <div className="u-row">
        {standing?.terms?.length ? <label className="u-row u-small">Grading period <Select auto value={term} onChange={setTerm} options={[["", "The latest in the list"], ...standing.terms.map((t: string) => [t, t] as [string, string])]} /></label> : null}
        <Button variant="primary" disabled={!base.config.grades.list_id} busy={busy && "Reading the grades list from Blackbaud…"} onClick={run}>{standing ? "Run again" : "Make the lists"}</Button>
      </div>
      {standing ? <>
        <div className="rd-lists">
          {["probation", "watch", "high_honors", "honors"].filter((k) => rules[k].on).map((k) => {
            const rows = standing.lists[k];
            return (
              <Sheet key={k} title={<>{NAMES[k]} <span className="u-muted">{rows.length}</span></>} hint={ruleText[k](rules[k])}>
                {rows.length ? <div className="u-stack">
                  <ul className="rd-standing">{rows.map((r: any, i: number) => <li key={i}><strong>{r.name}</strong> <span className="u-muted u-small">{r.why}</span></li>)}</ul>
                  <div><Button variant="quiet" size="small" onClick={() => copy(rows)}>Copy the names</Button></div>
                </div> : <p className="u-muted">Nobody this period.</p>}
              </Sheet>
            );
          })}
        </div>
        <p className="u-fine">{plural(standing.students, "student")} in the list{standing.term ? ` for ${standing.term}` : ""}. Made {when(standing.at)}; grades aren't kept, so make the lists again for the latest.</p>
      </> : null}
    </div>
  );
}

// --- Setup ---------------------------------------------------------------------------------

function Setup({ base }: { base: any }) {
  const qc = useQueryClient();
  const lists = useQuery<any>({ queryKey: ["/api/records/lists"], enabled: !!base.blackbaud });
  const [cfg, setCfg] = useState<any>(() => JSON.parse(JSON.stringify(base.config)));
  const [failing, setFailing] = useState<string>(base.config.failing.join(", "));
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  useUnsavedGuard(dirty);
  const change = (fn: (c: any) => void) => { const c = JSON.parse(JSON.stringify(cfg)); fn(c); setCfg(c); setDirty(true); };
  const save = async () => {
    setBusy(true);
    try { const out = await api<any>("/api/records/config", { transcript: cfg.transcript, grades: cfg.grades, failing, standing: cfg.standing }); qc.setQueryData([LIST], (b: any) => ({ ...b, config: out.config })); setDirty(false); toast("Saved."); }
    catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
  };
  const scale = Object.keys(base.scale).map((g) => [g, g] as [string, string]);
  return (
    <div className="u-stack">
      {!base.blackbaud ? <Notice tone="warn">Connect Blackbaud first: <a href="/blackbaud#setup">Blackbaud, Setup</a>. Lists are read with that connection.</Notice> : null}
      {lists.error ? <Notice tone="error">{(lists.error as Error).message}</Notice> : null}
      <p className="rd-lede"><Help text={`Blackbaud's API doesn't let staff read grades directly, so make two advanced lists in Blackbaud (Reporting, Manage lists) and choose them here. The account Insights connects to Blackbaud with needs access to them.`} /></p>
      <ListPart which="transcript" title="Transcript list (graduation audit)" hint="One row per student per course: the student's email (or name), the course code and title, the final grade, the credits earned, and the school year."
        lists={lists.data?.lists || []} c={cfg.transcript} change={(fn) => change((c) => fn(c.transcript))} />
      <ListPart which="grades" title="Grades list (academic standing)" hint="One row per student per course for each grading period: the student's email (or name), the course, the grade, and the grading period."
        lists={lists.data?.lists || []} c={cfg.grades} change={(fn) => change((c) => fn(c.grades))} />
      <Sheet title="Grades and the school's rules" hint="GPA uses a 4-point scale (A = 4, A- = 3.7 … F = 0), weighted by credits when the list has them. Grades that aren't letters (P, NC) don't count toward GPA.">
        <div className="u-stack">
          <Labelled label="Grades that earn no credit" hint="Separated by commas.">{(i) => <TextInput id={i} value={failing} onChange={(v) => { setFailing(v); setDirty(true); }} style={{ maxWidth: 320 }} />}</Labelled>
          {Object.keys(NAMES).map((k) => {
            const r = cfg.standing[k];
            const num = (f: string, label: string, step = 0.01) => <label className="u-row u-small">{label} <NumberInput step={step} min={0} value={r[f] === "" ? "" : Number(r[f])} onChange={(v) => change((c) => { c.standing[k][f] = v; })} style={{ width: 80 }} /></label>;
            const letter = (f: string, label: string) => <label className="u-row u-small">{label} <Select auto value={r[f]} onChange={(v) => change((c) => { c.standing[k][f] = v; })} options={scale} /></label>;
            return (
              <fieldset key={k} className="rd-rule">
                <legend><Check checked={!!r.on} onChange={(v) => change((c) => { c.standing[k].on = v; })}>{NAMES[k]}</Check></legend>
                <div className="u-row">
                  {k === "probation" ? <>{num("failing", "Failing grades", 1)}{num("below_count", "or this many grades", 1)}{letter("below", "below")}{num("max_gpa", "or GPA below")}</>
                    : k === "watch" ? <>{num("below_count", "This many grades", 1)}{letter("below", "below")}</>
                    : <>{num("min_gpa", "GPA at least")}{letter("lowest", "no grade below")}</>}
                </div>
              </fieldset>
            );
          })}
        </div>
      </Sheet>
      <div className="rd-save">{dirty ? <span className="u-muted u-small" role="status">Not saved yet.</span> : null}<Button variant="primary" disabled={!dirty} busy={busy && "Saving…"} onClick={save}>Save setup</Button></div>
    </div>
  );
}

function ListPart({ title, hint, lists, c, change }: { which: string; title: string; hint: string; lists: any[]; c: any; change: (fn: (c: any) => void) => void }) {
  const cols = useQuery<any>({ queryKey: [`/api/records/lists/${c.list_id}/columns`], enabled: !!c.list_id, staleTime: 5 * 60_000 });
  const found = { ...(cols.data?.found || {}), ...(c.columns || {}) };
  return (
    <Sheet title={title} hint={hint}>
      <div className="u-stack">
        <Labelled label="Blackbaud list">{(i) => <Select id={i} value={String(c.list_id || 0)} onChange={(v) => change((x) => { x.list_id = Number(v); x.name = lists.find((l) => String(l.id) === v)?.name || ""; x.columns = {}; })}
          options={[["0", lists.length ? "Choose a list" : "No lists to choose from"], ...lists.map((l) => [String(l.id), `${l.category ? `${l.category}: ` : ""}${l.name}`] as [string, string])]} />}</Labelled>
        {c.list_id ? (cols.isPending ? <Loading label="Reading the list's columns…" /> : cols.error ? <Notice tone="error">{(cols.error as Error).message}</Notice> : <>
          <p className="u-hint">{plural(cols.data.rows, "row")} read. Insights found these columns by their names; change any that's wrong.</p>
          <div className="u-form-grid">
            {Object.entries(WHAT).map(([k, t]) => <Labelled key={k} label={t}>{(i) => <Select id={i} value={found[k] || ""} onChange={(v) => change((x) => { x.columns = { ...(x.columns || {}), [k]: v }; })}
              options={[["", "—"], ...cols.data.columns.map((n: string) => [n, n] as [string, string])]} />}</Labelled>)}
          </div>
        </>) : null}
      </div>
    </Sheet>
  );
}
