// Class attendance: each student's absences and tardies in each class, read
// from a Blackbaud list, with watch and alert lines for each term or class.
// A student opens beside the list. As the classic page (class_attendance.js).

import { Who } from "../../ui/mark";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { api } from "../../lib/api";
import { useStored, useUnsavedGuard } from "../../lib/state";
import { ago } from "../../lib/time";
import { remember } from "../../shell/Find";
import { Button, Check, Labelled, Loading, Notice, NumberInput, PageHead, Select, Sheet, Tag, cx, plural, Help } from "../../ui/basics";
import { SidePanel, usePanel, WithPanel } from "../../ui/panel";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import "./attendance.css";
import { appName } from "../../lib/boot";

const LIST = "/api/class-attendance";
const WHAT: Record<string, string> = { email: "Student's email", name: "Student's name", first: "First name", last: "Last name",
  course: "Class (section)", date: "Date", kind: "Attendance or excuse type", category: "Excused or not (optional)",
  term: "Term", teacher: "Teacher's email (optional)" };
const KIND: [string, string][] = [["absent", "An absence"], ["excused", "An excused absence"], ["tardy", "A tardy"], ["ignore", "Not counted"]];
const day = (s?: string) => (s ? new Date(s + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "");
const LevelTag = ({ level }: { level?: string }) => (level ? <Tag tone={level === "alert" ? "red" : "amber"}>{level === "alert" ? "Alert" : "Watch"}</Tag> : null);
const lineText = (c: any) => `${c.course}${c.term ? ` (${c.term})` : ""}: ${c.count}${c.level === "alert" ? ` of ${c.alert}` : ` (watch ${c.watch}, alert ${c.alert})`}`;

export default function Attendance() {
  const q = useQuery<any>({ queryKey: [LIST], refetchInterval: 120_000 });
  const qc = useQueryClient();
  const { tab } = useParams();
  const loc = useLocation();
  const nav = useNavigate();
  const [panel, , close] = usePanel();
  useEffect(() => { document.title = `Class attendance · ${appName()}`; remember("Class attendance"); }, []);
  useEffect(() => {
    const h = loc.hash.slice(1);
    if (!h) return;
    const m = h.match(/^student\/(\d+)/);
    nav(m ? `/attendance?panel=student:${m[1]}` : `/attendance/${h}`, { replace: true });
  }, [loc.hash, nav]);
  // Read again if the last read is a few hours old; the list redraws if anything changed.
  useEffect(() => { api<any>(`${LIST}/refresh`, {}).then((o) => { if (o?.read) qc.invalidateQueries({ queryKey: [LIST] }); }).catch(() => {}); }, [qc]);
  const base = q.data;
  const cur = tab === "setup" && base?.manage ? "setup" : "students";
  const sid = panel?.startsWith("student:") ? panel.slice(8) : null;
  return (
    <WithPanel panel={sid && base ? <StudentPanel key={sid} base={base} id={sid} onClose={close} /> : null}>
      <PageHead kicker="Class attendance" title={cur === "setup" ? "Setup" : base?.manage === false ? "Your advisees" : "Students"} />
      {base?.manage ? <nav className="u-tabs" aria-label="Class attendance">
        <Link to="/attendance" aria-current={cur === "students" ? "page" : undefined}>Students</Link>
        <Link to="/attendance/setup" aria-current={cur === "setup" ? "page" : undefined}>Setup</Link>
      </nav> : null}
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : cur === "setup" ? <Setup base={base} /> : <Students base={base} />}
    </WithPanel>
  );
}

function ReadBar({ base }: { base: any }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const last = base.config.last_read || {};
  return (
    <div className="u-row between at-read">
      <span className="u-muted u-small">{last.at ? `Read from Blackbaud ${ago(last.at)}${last.by ? ` (${last.by})` : ""}. ${plural(last.students || 0, "student")} with absences or tardies${last.unmatched ? `; ${plural(last.unmatched, "row")} matched no student` : ""}.` : "Not read from Blackbaud yet."}</span>
      <Button disabled={!base.config.list.list_id || !base.blackbaud} busy={busy && "Reading the attendance list from Blackbaud…"} onClick={async () => {
        setBusy(true);
        try { await api(`${LIST}/read`, {}); await qc.invalidateQueries({ queryKey: [LIST] }); toast("Read from Blackbaud."); } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
      }}>Read now</Button>
    </div>
  );
}

function Students({ base }: { base: any }) {
  const [level, setLevel] = useStored("at-level", "flagged");
  const [year, setYear] = useStored("at-year", "");
  const [mine, setMine] = useStored("at-mine", false);
  const [panel, open] = usePanel();
  if (!base.config.list.list_id) {
    return (
      <div className="u-stack">
        <p className="at-lede">Each student's absences and tardies in each class, from Blackbaud, with lines for each term that flag students to their advisors and to the people who watch attendance.</p>
        <Notice tone="warn">{base.manage ? <>Choose the Blackbaud attendance list first, on <Link to="/attendance/setup">Setup</Link>.</> : "Not set up yet."}</Notice>
      </div>
    );
  }
  const all = base.students;
  const counts = { alert: all.filter((s: any) => s.level === "alert").length, watch: all.filter((s: any) => s.level === "watch").length };
  const years = [...new Set(all.map((s: any) => s.class_of).filter(Boolean))].sort() as number[];
  const anyMine = base.manage && all.some((s: any) => s.mine);
  const rows = all.filter((s: any) => (level === "all" || (level === "flagged" ? s.level : s.level === level)) && (!year || String(s.class_of) === year) && (!mine || s.mine));
  const r = base.config.rule;
  const chip = (k: string, t: string, n: number) => <button key={k} type="button" className="u-chip" aria-pressed={level === k} onClick={() => setLevel(k)}>{t} <span className="u-fine">{n}</span></button>;
  return (
    <div className="u-stack">
      <ReadBar base={base} />
      <p className="u-muted u-small at-rule">A student is flagged when their absences in one class reach its term's watch or alert line (the school's: watch {r.watch}, alert {r.alert}){r.excused ? ", excused absences included" : ", not counting excused absences"}{r.tardies ? `, with every ${r.tardies} tardies counting as one absence` : ""}. Their advisor hears on Home and in the summary email.</p>
      <Sheet flush>
        <div className="u-table-tools at-tools">
          <div className="u-chips" role="group" aria-label="Show">{chip("flagged", "At a line", counts.alert + counts.watch)}{chip("alert", "Alert", counts.alert)}{chip("watch", "Watch", counts.watch)}{chip("all", "Everyone in the list", all.length)}</div>
          {years.length > 1 ? <Select auto aria-label="Class of" value={year} onChange={setYear} options={[["", "Every class year"], ...years.map((y) => [String(y), `Class of ${y}`] as [string, string])]} /> : null}
          {anyMine ? <Check checked={mine} onChange={setMine}>My advisees</Check> : null}
        </div>
        <DataTable id="at-students" rows={rows} rowKey={(s: any) => String(s.id)} selected={panel?.startsWith("student:") ? panel.slice(8) : null} onOpen={(s: any) => open(`student:${s.id}`)}
          findText={(s: any) => `${s.name} ${s.classes.map((c: any) => c.course).join(" ")}`} findLabel="Find a student or class" noun={["student", "students"]}
          empty={all.length ? "Nobody matches." : "Nobody has absences or tardies in the list yet."}
          columns={[
            { key: "n", label: "Student", rowHeader: true, sort: (s: any) => s.name, render: (s: any) => <Who name={s.name} tone={undefined}><Hl>{s.name}</Hl>{s.new ? <> <Tag tone="mark">New this week</Tag></> : null}</Who> },
            { key: "y", label: "Class of", sort: (s: any) => s.class_of || 0, render: (s: any) => s.class_of || "" },
            { key: "a", label: "Advisor", sort: (s: any) => s.advisor || "", render: (s: any) => <Hl>{s.advisor || ""}</Hl> },
            { key: "l", label: "Classes at a line", sort: (s: any) => (s.level === "alert" ? 2 : s.level === "watch" ? 1 : 0) * 1000 + s.absences, render: (s: any) => {
              const at = s.classes.filter((c: any) => c.level);
              return at.length ? <ul className="at-lines">{at.map((c: any, i: number) => <li key={i}><LevelTag level={c.level} /> <span className="u-small">{lineText(c)}</span></li>)}</ul> : <span className="u-muted">None</span>;
            } },
            { key: "ab", label: "Absences", num: true, sort: (s: any) => s.absences, render: (s: any) => s.absences },
            { key: "r", label: "Last 2 weeks", num: true, sort: (s: any) => s.recent, render: (s: any) => <span className={s.recent ? "" : "u-muted"}>{s.recent}</span> },
            { key: "t", label: "Tardies", num: true, sort: (s: any) => s.tardies, render: (s: any) => <span className={s.tardies ? "" : "u-muted"}>{s.tardies}</span> },
          ]} />
      </Sheet>
    </div>
  );
}

function StudentPanel({ base, id, onClose }: { base: any; id: string; onClose: () => void }) {
  const [, open] = usePanel();
  const list = base.students;
  const i = list.findIndex((x: any) => String(x.id) === id);
  const s = list[i];
  const r = base.config.rule;
  const navs = { onPrev: i > 0 ? () => open(`student:${list[i - 1].id}`) : undefined, onNext: i >= 0 && i < list.length - 1 ? () => open(`student:${list[i + 1].id}`) : undefined };
  if (!s) return <SidePanel title="Student" onClose={onClose}><p className="u-muted">No absences or tardies for this student in Blackbaud's list this year.</p></SidePanel>;
  return (
    <SidePanel wide kicker={[s.class_of ? `Class of ${s.class_of}` : "", s.advisor ? `advisor ${s.advisor}` : ""].filter(Boolean).join(", ")} title={s.name} onClose={onClose} {...navs}
      foot={<a className="u-btn" href={`/students/${s.id}`}>Open their profile</a>}>
      <div className="u-stack">
        <div className="u-table-wrap"><table className="u-table at-classes">
          <thead><tr><th scope="col">Class</th><th scope="col" className="num">Absences</th><th scope="col" className="num">Excused</th><th scope="col" className="num">Tardies</th><th scope="col" className="num">Counted</th><th scope="col">Lines</th><th scope="col" className="num">Last 2 weeks</th><th scope="col">Last</th></tr></thead>
          <tbody>{s.classes.map((c: any, n: number) => (
            <tr key={n} className={cx(c.level && `lv-${c.level}`)}>
              <th scope="row">{c.course}{c.term ? <span className="u-fine" style={{ display: "block" }}>{c.term}</span> : null}</th>
              <td className="num">{c.absent + c.excused}</td><td className="num">{c.excused}</td><td className="num">{c.tardy}</td>
              <td className="num"><strong>{c.count}</strong> <LevelTag level={c.level} /></td>
              <td className="u-fine">watch {c.watch}, alert {c.alert}</td>
              <td className="num">{c.recent}</td><td>{day(c.last)}</td>
            </tr>
          ))}</tbody>
        </table></div>
        <p className="u-fine">Counted: what the lines are measured against (absences{r.excused ? ", excused ones included" : " that aren't excused"}{r.tardies ? `, plus one for every ${r.tardies} tardies` : ""}). Blackbaud has each day.</p>
      </div>
    </SidePanel>
  );
}

// --- Setup -------------------------------------------------------------------------------

function Setup({ base }: { base: any }) {
  const qc = useQueryClient();
  const lists = useQuery<any>({ queryKey: [`${LIST}/lists`], enabled: !!base.blackbaud });
  const [cfg, setCfg] = useState<any>(() => {
    const c = JSON.parse(JSON.stringify(base.config));
    // Terms: every term seen in the list, and any set before; a full-year term starts at twice the school's lines.
    for (const t of new Set([...(c.seen.terms || []), ...Object.keys(c.terms)])) {
      if (!c.terms[t]) { const yr = /year|^full|^fy$/i.test(t.replace(/[^a-z]/gi, "")); c.terms[t] = { watch: yr ? c.rule.watch * 2 : c.rule.watch, alert: yr ? c.rule.alert * 2 : c.rule.alert }; }
    }
    return c;
  });
  const [addCourse, setAddCourse] = useState("");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  useUnsavedGuard(dirty);
  const change = (fn: (c: any) => void) => { const c = JSON.parse(JSON.stringify(cfg)); fn(c); setCfg(c); setDirty(true); };
  const c = cfg.list;
  const cols = useQuery<any>({ queryKey: [`${LIST}/lists/${c.list_id}/columns`], enabled: !!c.list_id, staleTime: 5 * 60_000 });
  const found = { ...(cols.data?.found || {}), ...(c.columns || {}) };
  const kindValues: { value: string; guess: string }[] = (cfg.seen.kinds || []).map((v: string) => ({ value: v, guess: (cfg.guesses || {})[v] || "absent" }));
  (cols.data?.kinds || []).forEach((k: any) => { if (!kindValues.some((x) => x.value === k.value)) kindValues.push(k); });
  const r = cfg.rule;
  const line = (obj: any, set: (f: string, v: number | "") => void, label = "Watch at") => <>
    <label className="u-row u-small">{label} <NumberInput min={0} max={200} value={obj.watch} onChange={(v) => set("watch", v)} style={{ width: 76 }} /></label>
    <label className="u-row u-small">alert at <NumberInput min={0} max={200} value={obj.alert} onChange={(v) => set("alert", v)} style={{ width: 76 }} /></label>
  </>;
  const save = async () => {
    setBusy(true);
    try { await api(`${LIST}/config`, { list: cfg.list, kinds: cfg.kinds, rule: cfg.rule, terms: cfg.terms, courses: cfg.courses }); await qc.invalidateQueries({ queryKey: [LIST] }); setDirty(false); toast("Saved. Students were counted again with these lines."); }
    catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
  };
  const allLists = lists.data?.lists || [];
  return (
    <div className="u-stack">
      {!base.blackbaud ? <Notice tone="warn">Connect Blackbaud first: <a href="/blackbaud#setup">Blackbaud, Setup</a>. The list is read with that connection.</Notice> : null}
      {lists.error ? <Notice tone="error">{(lists.error as Error).message}</Notice> : null}
      <p className="at-lede"><Help text={`Blackbaud's API gives absences one day at a time and not by class, so make an advanced list in Blackbaud (Reporting, Manage lists) with one row per absence or tardy in a class, and choose it here. The account Insights connects to Blackbaud with needs access to it.`} /></p>
      <Sheet title="The attendance list" hint="Columns: the student's email (or name), the class (section), the date, the attendance or excuse type, and the term. Optional: whether it's excused, and the teacher's email (so teachers see their own classes on a profile).">
        <div className="u-stack">
          <Labelled label="Blackbaud list">{(i) => <Select id={i} value={String(c.list_id || 0)} onChange={(v) => change((x) => { x.list.list_id = Number(v); x.list.name = allLists.find((l: any) => String(l.id) === v)?.name || ""; x.list.columns = {}; })}
            options={[["0", allLists.length ? "Choose a list" : "No lists to choose from"], ...allLists.map((l: any) => [String(l.id), `${l.category ? `${l.category}: ` : ""}${l.name}`] as [string, string])]} />}</Labelled>
          {c.list_id ? (cols.isPending ? <Loading label="Reading the list's columns…" /> : cols.error ? <Notice tone="error">{(cols.error as Error).message}</Notice> : <>
            <p className="u-hint">{plural(cols.data.rows, "row")} read. Insights found these columns by their names; change any that's wrong.</p>
            <div className="u-form-grid">{Object.entries(WHAT).map(([k, t]) => <Labelled key={k} label={t}>{(i) => <Select id={i} value={found[k] || ""} onChange={(v) => change((x) => { x.list.columns = { ...(x.list.columns || {}), [k]: v }; })}
              options={[["", "—"], ...cols.data.columns.map((n: string) => [n, n] as [string, string])]} />}</Labelled>)}</div>
          </>) : null}
        </div>
      </Sheet>
      <Sheet title="What each attendance type counts as" hint="From the types in the list. Field trips and school activities usually aren't counted.">
        {kindValues.length ? <div className="u-form-grid">{kindValues.map((k) => <Labelled key={k.value} label={k.value || "(blank)"}>{(i) => <Select id={i} value={cfg.kinds[k.value] || k.guess || "absent"}
          onChange={(v) => change((x) => { x.kinds[k.value] = v; })} options={KIND} />}</Labelled>)}</div> : <p className="u-muted">Choose the list to see its attendance types.</p>}
      </Sheet>
      <Sheet title="The school's lines" hint="For any class without its term's or its own. Lines are absences in one class this school year.">
        <div className="u-stack">
          <div className="u-row">{line(r, (f, v) => change((x) => { x.rule[f] = v; }))}</div>
          <Check checked={!!r.excused} onChange={(v) => change((x) => { x.rule.excused = v; })}>Count excused absences</Check>
          <label className="u-row u-small">Every <NumberInput min={0} max={200} value={r.tardies} onChange={(v) => change((x) => { x.rule.tardies = v; })} style={{ width: 76 }} /> tardies count as one absence (0: tardies don't count)</label>
        </div>
      </Sheet>
      <Sheet title="Lines for each term" hint="A full-year class meets about twice as often as a semester's, so its lines start here at twice the school's. Change any; they apply once you save.">
        {Object.keys(cfg.terms).length ? <div className="at-setlines">{Object.keys(cfg.terms).map((t) => (
          <div key={t} className="u-row"><strong className="at-name">{t}</strong>{line(cfg.terms[t], (f, v) => change((x) => { x.terms[t][f] = v; }))}</div>
        ))}</div> : <p className="u-muted">Terms show here once the list has been read (it needs a Term column). Until then, the school's lines apply to every class.</p>}
      </Sheet>
      <Sheet title="Classes with their own lines" hint="For a class that meets more or less often than others in its term.">
        <div className="u-stack">
          {Object.keys(cfg.courses).length ? <div className="at-setlines">{Object.keys(cfg.courses).map((n) => (
            <div key={n} className="u-row"><strong className="at-name">{n}</strong>{line(cfg.courses[n], (f, v) => change((x) => { x.courses[n][f] = v; }))}
              <Button variant="quiet" size="small" onClick={() => change((x) => { delete x.courses[n]; })}>Remove</Button></div>
          ))}</div> : <p className="u-muted">None: every class uses its term's lines.</p>}
          <div className="u-row">
            <Select auto aria-label="A class" value={addCourse} onChange={setAddCourse} options={[["", (cfg.seen.courses || []).length ? "Choose a class" : "No classes read yet"], ...(cfg.seen.courses || []).map((n: string) => [n, n] as [string, string])]} />
            <Button disabled={!addCourse || !!cfg.courses[addCourse]} onClick={() => { change((x) => { x.courses[addCourse] = { watch: r.watch, alert: r.alert }; }); setAddCourse(""); }}>Give it its own lines</Button>
          </div>
        </div>
      </Sheet>
      <div className="at-save">{dirty ? <span className="u-muted u-small" role="status">Not saved yet.</span> : null}<Button variant="primary" disabled={!dirty} busy={busy && "Saving…"} onClick={save}>Save setup</Button></div>
    </div>
  );
}
