// College counseling: questionnaires, college lists and letters of
// recommendation. Students answer and keep their list; teachers answer
// letter requests; counselors see it all, with any student beside the list.
// As the classic page (counseling.js).

import { Who } from "../../ui/mark";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { api } from "../../lib/api";
import { useStored } from "../../lib/state";
import { shortDate } from "../../lib/time";
import { remember } from "../../shell/Find";
import { Button, Check, Figure, Figures, Labelled, Loading, Notice, NumberInput, PageHead, Select, Sheet, Tag, TextArea, TextInput, cx, plural } from "../../ui/basics";
import { PanelSection, SidePanel, usePanel, WithPanel } from "../../ui/panel";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import { day } from "../requests/util";
import { Answer, StudentColleges, StudentForms, StudentLetters, TeacherLetters } from "./People";
import { Builder, Questionnaires, Responses } from "./Questionnaires";
import { Answers, CollegeEditor, LIST, RecTag, StageTag, copy, download, gradeYears, on, yearLabel } from "./shared";
import "./counseling.css";
import { appName } from "../../lib/boot";

export default function Counseling() {
  const q = useQuery<any>({ queryKey: [LIST], refetchInterval: 90_000 });
  const { a = "", b = "", c = "" } = useParams();
  const loc = useLocation();
  const nav = useNavigate();
  const [panel, , close] = usePanel();
  useEffect(() => { document.title = `College counseling · ${appName()}`; remember("College counseling"); }, []);
  // Links from before: #student/123, #form/abc/edit, #letters.
  useEffect(() => { const h = loc.hash.slice(1); if (h) nav(`/counseling/${h}`, { replace: true }); }, [loc.hash, nav]);
  if (q.isPending) return <><PageHead kicker="College counseling" title="College counseling" /><Loading /></>;
  if (q.error) return <><PageHead kicker="College counseling" title="College counseling" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const base = q.data;
  const me = base.me;
  const tabs: [string, string][] = [];
  if (me.counselor) {
    tabs.push(["students", "Students"]);
    if (on(base, "questionnaires")) tabs.push(["forms", "Questionnaires"]);
    if (on(base, "letters")) tabs.push(["letters", "Letters"]);
    if (on(base, "lists")) tabs.push(["deadlines", "Deadlines"], ["results", "Results"]);
  } else if (base.student) {
    if (on(base, "questionnaires")) tabs.push(["forms", "To do"]);
    if (on(base, "lists") && base.student.keeps_list !== false) tabs.push(["colleges", "My colleges"]);
    if (on(base, "letters") && (base.student.can_request || base.student.recs.length)) tabs.push(["letters", "Letters"]);
    if (!tabs.length) tabs.push(["forms", "To do"]);
  } else tabs.push(["letters", "Letter requests"]);
  const cur = a === "student" ? "students" : a === "form" ? "forms" : (tabs.find((t) => t[0] === a) || tabs[0])[0];
  const kicker = base.student?.class_of ? `Class of ${base.student.class_of}` : "College counseling";

  let title = "College counseling", body: React.ReactNode = null, actions: React.ReactNode = null;
  if (me.counselor) {
    if (a === "student" && b) { body = <StudentPage base={base} id={b} />; title = ""; }
    else if (a === "form" && b === "new") { title = "New questionnaire"; body = <Builder base={base} template={c} />; }
    else if (a === "form" && c === "edit") { title = "Edit questionnaire"; body = <Builder base={base} id={b} />; }
    else if (a === "form" && c === "responses") { title = ""; body = <Responses base={base} id={b} />; }
    else if (cur === "forms" && on(base, "questionnaires")) { title = "Questionnaires"; body = <Questionnaires base={base} />; }
    else if (cur === "letters" && on(base, "letters")) { title = "Letters of recommendation"; body = <Letters base={base} />; }
    else if (cur === "deadlines" && on(base, "lists")) { title = "Deadlines"; body = <Deadlines />; }
    else if (cur === "results" && on(base, "lists")) { title = "Results"; body = <Results base={base} />; }
    else { title = "Students"; body = <Caseload base={base} />; }
  } else if (base.student) {
    if (a === "form" && b) { const f = base.student.forms.find((x: any) => x.id === b); title = f?.title || "Questionnaire"; body = <Answer key={b} base={base} id={b} />; }
    else if (cur === "colleges") { title = "My colleges"; body = <StudentColleges base={base} />; }
    else if (cur === "letters") { title = "Letters of recommendation"; body = <StudentLetters base={base} />; }
    else body = on(base, "questionnaires") ? <StudentForms base={base} /> : <p className="u-muted">Nothing from your counselor here right now.</p>;
  } else { title = "Letter requests"; body = <TeacherLetters base={base} />; }
  if (me.counselor && cur === "forms" && !b) actions = <Button variant="primary" onClick={() => nav("/counseling/form/new")}>New questionnaire</Button>;
  const sid = panel?.startsWith("student:") ? panel.slice(8) : null;
  return (
    <WithPanel panel={sid && me.counselor ? <StudentPanel key={sid} base={base} id={sid} onClose={close} /> : null}>
      {title ? <PageHead kicker={me.counselor ? "College counseling" : kicker} title={title} actions={actions} /> : null}
      {tabs.length > 1 && title && !(a === "form" && base.student) ? (
        <nav className="u-tabs" aria-label="College counseling">
          {tabs.map(([k, t]) => <Link key={k} to={`/counseling/${k}`} aria-current={k === cur ? "page" : undefined}>{t}</Link>)}
        </nav>
      ) : null}
      {body}
    </WithPanel>
  );
}

// --- Students (counselors) ---------------------------------------------------------------

function Caseload({ base }: { base: any }) {
  const q = useQuery<any>({ queryKey: ["/api/counseling/caseload"], staleTime: 60_000 });
  const [cls, setCls] = useStored("cc-class", "");
  const [panel, open] = usePanel();
  if (q.isPending) return <Loading label="Loading students…" />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const d = q.data;
  const year = cls || String(d.years.includes(base.senior_class) ? base.senior_class : d.years[0] || "all");
  const rows = d.students.filter((s: any) => year === "all" || String(s.class_of) === year);
  const forms = on(base, "questionnaires"), letters = on(base, "letters"), lists = on(base, "lists");
  return (
    <Sheet flush>
      <DataTable id="cc-students" rows={rows} rowKey={(s: any) => String(s.student_id)} selected={panel?.startsWith("student:") ? panel.slice(8) : null} onOpen={(s: any) => open(`student:${s.student_id}`)}
        findText={(s: any) => s.name} findLabel="Search students" noun={["student", "students"]}
        empty={d.students.length ? "Nothing matches." : "No students yet. They appear once the 4-year planner has read every student from Canvas, or as students open College counseling."}
        tools={<Select auto aria-label="Class year" value={year} onChange={setCls} options={[["all", "Every class year"], ...d.years.map((y: number) => [String(y), yearLabel(base, y)] as [string, string])]} />}
        columns={[
          { key: "name", label: "Student", rowHeader: true, sort: (s: any) => s.name, render: (s: any) => <Who name={s.name} tone={undefined}><Hl>{s.name}</Hl>{year === "all" && s.class_of ? <span className="u-fine"> {s.class_of}</span> : null}</Who> },
          ...(forms ? [{ key: "forms", label: "Questionnaires", sort: (s: any) => s.progress.forms_done - s.progress.forms_open,
            render: (s: any) => s.progress.forms_open ? <span className={s.progress.forms_done < s.progress.forms_open ? "cc-hot" : ""}>{s.progress.forms_done} of {s.progress.forms_open}</span> : <span className="u-muted">–</span> }] : []),
          ...(letters ? [{ key: "recs", label: "Letters", sort: (s: any) => s.progress.recs_writing, render: (s: any) => {
            const p = s.progress;
            return p.recs ? <>{p.recs_writing} writing{p.recs_sent ? `, ${p.recs_sent} sent` : ""}{p.recs > p.recs_writing ? <span className="u-muted"> ({p.recs - p.recs_writing} waiting)</span> : null}</> : <span className="u-muted">–</span>;
          } }] : []),
          ...(lists ? [
            { key: "colleges", label: "Colleges", num: true, sort: (s: any) => s.progress.colleges, render: (s: any) => s.progress.colleges ? <>{s.progress.colleges}{s.progress.submitted ? <span className="u-muted u-small"> ({s.progress.submitted} sent)</span> : null}</> : <span className="u-muted">–</span> },
            { key: "deadline", label: "Next deadline", sort: (s: any) => s.progress.next_deadline || "9", render: (s: any) => s.progress.next_deadline ? day(s.progress.next_deadline) : "" },
            { key: "results", label: "Results", render: (s: any) => s.progress.enrolling ? <Tag tone="green">Enrolling: {s.progress.enrolling}</Tag> : s.progress.admitted ? `${s.progress.admitted} admitted` : "" },
          ] : []),
        ]} />
    </Sheet>
  );
}

function useStudent(id: string) {
  return useQuery<any>({ queryKey: [`/api/counseling/students/${encodeURIComponent(id)}`] });
}

function StudentPanel({ base, id, onClose }: { base: any; id: string; onClose: () => void }) {
  const q = useStudent(id);
  const nav = useNavigate();
  const s = q.data;
  return (
    <SidePanel wide kicker={s ? [s.class_of ? `Class of ${s.class_of}` : "", s.email].filter(Boolean).join(", ") : "College counseling"} title={s?.name || "Loading…"} onClose={onClose}
      foot={s ? <><Button onClick={() => nav(`/counseling/student/${id}`)}>Open their page</Button>{s.email ? <Button variant="quiet" onClick={() => copy(s.email, "their email")}>Copy email</Button> : null}</> : null}>
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : <StudentBody base={base} s={s} id={id} />}
    </SidePanel>
  );
}

function StudentPage({ base, id }: { base: any; id: string }) {
  const q = useStudent(id);
  const s = q.data;
  useEffect(() => { if (s) document.title = `${s.name} · ${appName()}`; }, [s]);
  return (
    <>
      <PageHead kicker={s ? [s.class_of ? `Class of ${s.class_of}` : "", s.email].filter(Boolean).join(", ") : "College counseling"} title={s?.name || "Loading…"}
        actions={s?.email ? <Button variant="quiet" onClick={() => copy(s.email, "their email")}>Copy email</Button> : null} />
      <p className="cc-back"><Link to="/counseling/students">← Students</Link> <span aria-hidden="true">·</span> <a href={`/students/${id}`}>Profile</a></p>
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : <StudentBody base={base} s={s} id={id} full />}
    </>
  );
}

function StudentBody({ base, s, id, full }: { base: any; s: any; id: string; full?: boolean }) {
  const qc = useQueryClient();
  const p = s.progress;
  const forms = s.forms.filter((f: any) => f.status !== "draft");
  const [note, setNote] = useState("");
  const [kind, setKind] = useState("note");
  const [busy, setBusy] = useState(false);
  const Section = full ? ({ title, children }: { title: string; children: React.ReactNode }) => <Sheet title={title}>{children}</Sheet> : PanelSection;
  return (
    <div className="u-stack cc-student">
      <Figures>
        {on(base, "questionnaires") ? <Figure value={p.forms_open ? `${p.forms_done} of ${p.forms_open}` : "–"} label="questionnaires sent" hot={p.forms_open > p.forms_done} /> : null}
        {on(base, "letters") ? <Figure value={p.recs_writing} label="teachers writing" hot={p.recs_writing < 2} /> : null}
        {on(base, "lists") ? <><Figure value={p.colleges} label="colleges" /><Figure value={p.submitted} label="applications sent" /><Figure value={p.next_deadline ? day(p.next_deadline) : "–"} label="next deadline" /></> : null}
      </Figures>
      {on(base, "lists") ? <Section title="College list"><CollegeEditor key={s.student_id} base={base} colleges={s.colleges} url={`/api/counseling/students/${id}/colleges`} label="Save list"
        onSaved={() => qc.invalidateQueries({ queryKey: [`/api/counseling/students/${encodeURIComponent(id)}`] })} /></Section> : null}
      {on(base, "letters") ? <Section title="Letters of recommendation">
        {s.recs.length ? <ul className="cc-recs">{s.recs.map((r: any) => <li key={r.id}><div><strong>{r.teacher_name}</strong> <span className="u-muted u-small">{r.course}, asked {shortDate(r.requested_at)}</span></div>
          <RecTag base={base} s={r.status} />{r.teacher_note ? <p className="cc-note">{r.teacher_note}</p> : null}</li>)}</ul> : <p className="u-muted">No requests yet.</p>}
      </Section> : null}
      {forms.length ? <Section title="Questionnaires">
        {forms.map((f: any) => <details key={f.id} className="cc-form"><summary><span className="u-grow">{f.title}</span>
          <Tag tone={f.mine.status === "submitted" ? "green" : f.mine.status === "draft" ? "amber" : undefined}>{f.mine.status === "submitted" ? `Sent ${shortDate(f.mine.submitted_at)}` : f.mine.status === "draft" ? "Started" : "Not started"}</Tag></summary>
          <Answers questions={f.questions} answers={f.mine.answers || {}} /></details>)}
      </Section> : null}
      {on(base, "notes") ? <Section title="Counselor notes">
        <div className="u-stack">
          <p className="u-muted u-small">Only counselors see these.</p>
          <div className="u-row"><Select auto aria-label="Kind of note" value={kind} onChange={setKind} options={[["note", "Note"], ["meeting", "Meeting"], ["family", "Family contact"]]} /></div>
          <TextArea rows={3} maxLength={4000} value={note} onChange={setNote} keep={`cc-note:${location.pathname}${location.search}`} aria-label="Note" placeholder="A note only counselors see: a meeting, a call with family, something to remember." />
          <div className="u-row end"><Button disabled={!note.trim()} busy={busy && "Adding…"} onClick={async () => {
            setBusy(true);
            try { await api(`/api/counseling/students/${id}/notes`, { text: note, kind }); setNote(""); await qc.invalidateQueries({ queryKey: [`/api/counseling/students/${encodeURIComponent(id)}`] }); toast("Note added."); }
            catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
          }}>Add note</Button></div>
          {(s.notes || []).length ? <ul className="cc-notes">{s.notes.map((n: any, i: number) => <li key={i}><span className="u-fine">{shortDate(n.at)}, {n.by}{n.kind && n.kind !== "note" ? `, ${n.kind === "meeting" ? "Meeting" : "Family contact"}` : ""}</span><p>{n.text}</p></li>)}</ul> : null}
        </div>
      </Section> : null}
    </div>
  );
}

// --- Letters (counselors) ----------------------------------------------------------------

function Letters({ base }: { base: any }) {
  const qc = useQueryClient();
  const q = useQuery<any>({ queryKey: ["/api/counseling/letters"] });
  const [, open] = usePanel();
  if (q.isPending) return <Loading />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const d = q.data;
  const shortEmails = d.short.map((s: any) => s.email).filter(Boolean);
  return (
    <div className="u-stack">
      <div className="cc-two">
        <Sheet flush title="Each teacher's letters">
          <DataTable id="cc-teachers" rows={d.teachers} rowKey={(t: any) => t.teacher_name} noun={["teacher", "teachers"]} empty="No requests yet." findText={(t: any) => t.teacher_name} findLabel="Find a teacher"
            columns={[
              { key: "t", label: "Teacher", rowHeader: true, sort: (t: any) => t.teacher_name, render: (t: any) => <Hl>{t.teacher_name}</Hl> },
              { key: "r", label: "Asked", num: true, sort: (t: any) => t.requested, render: (t: any) => <span className={t.requested ? "cc-hot" : ""}>{t.requested}</span> },
              { key: "a", label: "Writing", num: true, sort: (t: any) => t.accepted, render: (t: any) => t.accepted },
              { key: "s", label: "Sent", num: true, sort: (t: any) => t.submitted, render: (t: any) => t.submitted },
              { key: "d", label: "Declined", num: true, sort: (t: any) => t.declined, render: (t: any) => t.declined },
            ]} />
        </Sheet>
        <Sheet title="Fewer than two teachers writing">
          <div className="u-stack">
            {d.short.length ? <p className="u-small">{d.short.map((s: any, i: number) => <span key={s.student_id ?? i}>{i ? ", " : ""}<button type="button" className="u-link" onClick={() => open(`student:${s.student_id}`)}>{s.name}</button>{s.asked ? <span className="u-muted"> ({s.asked} asked)</span> : null}</span>)}</p>
              : <p className="u-muted">Everyone has two or more.</p>}
            {shortEmails.length ? <div><Button onClick={() => copy(shortEmails.join(", "), plural(shortEmails.length, "email"))}>Copy {plural(shortEmails.length, "email")}</Button></div> : null}
          </div>
        </Sheet>
      </div>
      <Sheet flush title="Every request">
        <DataTable id="cc-letters" rows={d.letters} rowKey={(r: any) => r.id} onOpen={(r: any) => open(`student:${r.student_id}`)} noun={["request", "requests"]} empty="No requests yet."
          findText={(r: any) => `${r.student_name} ${r.teacher_name} ${r.course}`} findLabel="Find a student, teacher or class"
          columns={[
            { key: "s", label: "Student", rowHeader: true, sort: (r: any) => r.student_name, render: (r: any) => <Hl>{r.student_name}</Hl> },
            { key: "t", label: "Teacher", sort: (r: any) => r.teacher_name, render: (r: any) => <Hl>{r.teacher_name}</Hl> },
            { key: "c", label: "Class", render: (r: any) => <Hl>{r.course}</Hl> },
            { key: "st", label: "Status", sort: (r: any) => r.status, render: (r: any) => <RecTag base={base} s={r.status} /> },
            { key: "at", label: "Asked", sort: (r: any) => r.requested_at, render: (r: any) => shortDate(r.requested_at) },
          ]} />
      </Sheet>
      <LetterSettings base={base} st={d.settings} onSaved={() => { qc.invalidateQueries({ queryKey: [LIST] }); qc.invalidateQueries({ queryKey: ["/api/counseling/letters"] }); }} />
    </div>
  );
}

function LetterSettings({ base, st, onSaved }: { base: any; st: any; onSaved: () => void }) {
  const [max, setMax] = useState<number | "">(st.rec_max);
  const [due, setDue] = useState(st.rec_due || "");
  const [note, setNote] = useState(st.rec_note || "");
  const [years, setYears] = useState<number[]>(st.rec_classes || []);
  const [busy, setBusy] = useState(false);
  return (
    <details className="u-sheet cc-settings">
      <summary className="u-sheet-h">Letter request settings</summary>
      <div className="u-sheet-body u-stack">
        <fieldset className="cc-fieldset"><legend className="u-label">Who can ask</legend>
          <div className="u-row">{gradeYears(base).map((y) => <Check key={y} checked={years.includes(y)} onChange={(v) => setYears(v ? [...years, y] : years.filter((x) => x !== y))}>{yearLabel(base, y)}</Check>)}</div></fieldset>
        <div className="u-form-grid">
          <Labelled label="Teachers per student, at most">{(id) => <NumberInput id={id} min={1} max={6} value={max} onChange={setMax} style={{ width: 90 }} />}</Labelled>
          <Labelled label="Ask by">{(id) => <TextInput id={id} type="date" value={due} onChange={setDue} />}</Labelled>
        </div>
        <Labelled label="Note for students" wide>{(id) => <TextArea id={id} rows={3} maxLength={2000} value={note} onChange={setNote} placeholder="Shown to students above the request form, e.g. ask in person first." />}</Labelled>
        <p className="u-hint">The questions students answer for each teacher are the ones teachers asked for on the old form. Ask for a change and it can be edited here later.</p>
        <div className="u-row end"><Button variant="primary" busy={busy && "Saving…"} onClick={async () => {
          setBusy(true);
          try { await api("/api/counseling/letters/settings", { rec_max: max, rec_due: due, rec_note: note, rec_classes: years.map(String) }); toast("Saved."); onSaved(); }
          catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
        }}>Save</Button></div>
      </div>
    </details>
  );
}

// --- Deadlines and results ----------------------------------------------------------------

function Deadlines() {
  const q = useQuery<any>({ queryKey: ["/api/counseling/deadlines?days=45"] });
  const [, open] = usePanel();
  if (q.isPending) return <Loading />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const d = q.data;
  const late = d.deadlines.filter((r: any) => r.late).length;
  return (
    <>
      <p className="cc-lede"><strong>{plural(d.deadlines.length - late, "application")}</strong> due in the next 45 days{late ? <>, and <strong className="cc-hot">{late} past due</strong> but not marked sent</> : ""}.</p>
      <Sheet flush>
        <DataTable id="cc-deadlines" rows={d.deadlines} rowKey={(r: any, ) => `${r.student_id}-${r.name}-${r.deadline}`} onOpen={(r: any) => open(`student:${r.student_id}`)} noun={["application", "applications"]}
          empty="No deadlines in the next 45 days." findText={(r: any) => `${r.student_name} ${r.name}`} findLabel="Find a student or college" rowClass={(r: any) => cx(r.late && "cc-late")}
          columns={[
            { key: "due", label: "Due", sort: (r: any) => r.deadline, render: (r: any) => <span className={r.late ? "cc-hot" : ""}>{day(r.deadline)}</span> },
            { key: "s", label: "Student", rowHeader: true, sort: (r: any) => r.student_name, render: (r: any) => <Hl>{r.student_name}</Hl> },
            { key: "c", label: "College", sort: (r: any) => r.name, render: (r: any) => <Hl>{r.name}</Hl> },
            { key: "p", label: "Plan", sort: (r: any) => r.plan, render: (r: any) => r.plan },
            { key: "st", label: "Where it stands", sort: (r: any) => r.stage, render: (r: any) => <StageTag s={r.stage} /> },
          ]} />
      </Sheet>
    </>
  );
}

function Results({ base }: { base: any }) {
  const [cls, setCls] = useStored("cc-results", "");
  const q = useQuery<any>({ queryKey: [`/api/counseling/results${cls ? `?class_of=${cls}` : ""}`], placeholderData: keepPreviousData });
  if (q.isPending) return <Loading />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const d = q.data;
  const total = d.colleges.reduce((a: number, c: any) => a + c.applied, 0), admits = d.colleges.reduce((a: number, c: any) => a + c.admitted, 0);
  const K = ["applied", "admitted", "waitlisted", "deferred", "denied", "enrolling", "pending"];
  const L = ["Applied", "Admitted", "Waitlisted", "Deferred", "Denied", "Enrolling", "Waiting"];
  return (
    <div className={cx("u-stack", q.isPlaceholderData && "cc-busy")}>
      <div className="u-row between">
        <Figures><Figure value={d.students} label="students applying" /><Figure value={total} label="applications" /><Figure value={admits} label="admissions" /><Figure value={d.colleges.length} label="colleges" /></Figures>
        <span className="u-row">
          <Select auto aria-label="Class year" value={String(d.class_of)} onChange={setCls} options={[base.senior_class - 3, base.senior_class - 2, base.senior_class - 1, base.senior_class].map((y: number) => [String(y), `Class of ${y}`] as [string, string])} />
          <Button disabled={!d.colleges.length} onClick={() => download(`results_${d.class_of}.csv`, [["College", ...L.slice(0, 6), "Waiting to hear"], ...d.colleges.map((c: any) => [c.name, ...K.map((k) => c[k])])])}>Download CSV</Button>
        </span>
      </div>
      <Sheet flush title="By college">
        <DataTable id="cc-results" rows={d.colleges} rowKey={(c: any) => c.name} noun={["college", "colleges"]} empty="No applications marked sent yet for this class." findText={(c: any) => c.name} findLabel="Find a college"
          columns={[{ key: "name", label: "College", rowHeader: true, sort: (c: any) => c.name, render: (c: any) => <Hl>{c.name}</Hl> },
            ...K.map((k, i) => ({ key: k, label: L[i], num: true, sort: (c: any) => c[k], render: (c: any) => <span className={c[k] ? "" : "u-muted"}>{c[k]}</span> }))]} />
      </Sheet>
      {d.plans.length ? (
        <Sheet flush title="By plan">
          <DataTable id="cc-plans" rows={d.plans} rowKey={(p: any) => p.plan} noun={["plan", "plans"]}
            columns={[{ key: "plan", label: "Plan", rowHeader: true, sort: (p: any) => p.plan, render: (p: any) => p.plan },
              { key: "a", label: "Applied", num: true, sort: (p: any) => p.applied, render: (p: any) => p.applied },
              { key: "b", label: "Admitted", num: true, sort: (p: any) => p.admitted, render: (p: any) => p.admitted },
              { key: "r", label: "Rate", num: true, sort: (p: any) => (p.applied ? p.admitted / p.applied : 0), render: (p: any) => p.applied ? `${Math.round((100 * p.admitted) / p.applied)}%` : "" }]} />
        </Sheet>
      ) : null}
    </div>
  );
}
