// College counseling for students (questionnaires, their college list,
// letter requests) and for teachers (letter requests to answer).

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "../../lib/api";
import { useUnsavedGuard } from "../../lib/state";
import { shortDate } from "../../lib/time";
import { Asked, FullHeading } from "../../ui/asked";
import { Button, Labelled, Loading, Notice, Select, Sheet, TextArea, TextInput, plural } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { toast } from "../../ui/toast";
import { day } from "../requests/util";
import { Answers, CollegeEditor, LIST, QuestionInput, RecTag } from "./shared";

function useSetStudent() {
  const qc = useQueryClient();
  return (student: any) => qc.setQueryData([LIST], (b: any) => (b ? { ...b, student: { ...b.student, ...student } } : b));
}

export function StudentForms({ base }: { base: any }) {
  const s = base.student;
  const todo = s.forms.filter((f: any) => f.status === "open" && f.mine.status !== "submitted");
  const done = s.forms.filter((f: any) => f.mine.status === "submitted");
  return (
    <div className="u-stack">
      <p className="cc-lede">{todo.length ? <><strong>{plural(todo.length, "questionnaire")}</strong> for your counselor.</> : "Nothing to fill in right now."}</p>
      {todo.length ? (
        <ul className="cc-todo">{todo.map((f: any) => (
          <li key={f.id}><Link className="cc-todo-card" to={`/counseling/form/${f.id}`}>
            <strong>{f.title}</strong>
            <span className="u-muted u-small">{f.mine.status === "draft" ? "Started: finish and send it" : plural(f.questions.length, "question")}</span>
            {f.due ? <span className="cc-due">Due {day(f.due)}</span> : null}
          </Link></li>
        ))}</ul>
      ) : null}
      {done.length ? (
        <Sheet title="Sent">
          <ul className="cc-plain">{done.map((f: any) => <li key={f.id}><Link to={`/counseling/form/${f.id}`}>{f.title}</Link> <span className="u-muted u-small">sent {shortDate(f.mine.submitted_at)}{f.status === "open" ? " (you can still change it)" : ""}</span></li>)}</ul>
        </Sheet>
      ) : null}
    </div>
  );
}

export function Answer({ base, id }: { base: any; id: string }) {
  const f = base.student.forms.find((x: any) => x.id === id);
  const setStudent = useSetStudent();
  const nav = useNavigate();
  const [values, setValues] = useState<Record<string, any>>(() => ({ ...(f?.mine.answers || {}) }));
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState("");
  const [saved, setSaved] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useUnsavedGuard(dirty);
  const save = async (submit: boolean, quiet = false) => {
    clearTimeout(timer.current);
    if (!quiet) setBusy(submit ? "Sending…" : "Saving…");
    try {
      setStudent(await api(`/api/counseling/answers/${id}`, { answers: values, submit }));
      setDirty(false);
      if (submit) { toast("Sent. Thank you!"); nav("/counseling/forms"); return; }
      setSaved(`Saved ${new Date().toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}.`);
    } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  // The timer saves what's typed by then, not what was there when it started.
  const latest = useRef(save);
  latest.current = save;
  useEffect(() => () => clearTimeout(timer.current), []);
  if (!f) return <Notice tone="error">That questionnaire isn't open for you.</Notice>;
  const closed = f.status !== "open";
  return (
    <div className="u-stack cc-answer">
      <p className="cc-back"><Link to="/counseling/forms">← College counseling</Link></p>
      {f.intro ? <Sheet><div className="cc-intro">{f.intro.split(/\n+/).map((t: string, i: number) => <p key={i}>{t}</p>)}</div></Sheet> : null}
      {closed ? <Notice>This questionnaire is closed, so your answers can't change now.</Notice> : null}
      <Sheet><div className="u-stack cc-qs">{f.questions.map((q: any) => <QuestionInput key={q.id} q={q} value={values[q.id]} disabled={closed}
        onChange={(v) => { setValues((o) => ({ ...o, [q.id]: v })); setDirty(true); setSaved(""); clearTimeout(timer.current); timer.current = setTimeout(() => latest.current(false, true), 4000); }} />)}</div></Sheet>
      {closed ? null : (
        <div className="cc-foot">
          <span className="u-muted u-small" role="status">{saved || (dirty ? "Saves as you go." : "")}</span>
          <Button busy={busy === "Saving…" && busy} onClick={() => save(false)}>Save for later</Button>
          <Button variant="primary" busy={busy === "Sending…" && busy} onClick={() => save(true)}>{f.mine.status === "submitted" ? "Send changes" : "Send to my counselor"}</Button>
        </div>
      )}
    </div>
  );
}

export function StudentColleges({ base }: { base: any }) {
  const s = base.student;
  const setStudent = useSetStudent();
  return (
    <div className="u-stack">
      <p className="cc-lede">{s.colleges.length ? <><strong>{plural(s.colleges.length, "college")}</strong>{s.progress.next_deadline ? `. Next deadline ${day(s.progress.next_deadline)}.` : "."}</> : "Keep your list here: your counselor sees it and can help with deadlines."}</p>
      <Sheet><CollegeEditor base={base} colleges={s.colleges} url={`/api/counseling/students/${s.student_id}/colleges`} onSaved={setStudent} /></Sheet>
    </div>
  );
}

export function StudentLetters({ base }: { base: any }) {
  const s = base.student;
  const setStudent = useSetStudent();
  const confirm = useConfirm();
  const active = s.recs.filter((r: any) => r.status !== "withdrawn");
  return (
    <div className="u-stack">
      {base.rec.note ? <Sheet><div className="cc-intro">{base.rec.note.split(/\n+/).map((t: string, i: number) => <p key={i}>{t}</p>)}</div></Sheet> : null}
      <Sheet title="Your requests">
        {active.length ? <ul className="cc-recs">{active.map((r: any) => (
          <li key={r.id}>
            <div><strong>{r.teacher_name}</strong> <span className="u-muted">{r.course}</span></div>
            <RecTag base={base} s={r.status} />
            {r.status === "requested" || r.status === "accepted" ? <Button variant="quiet" size="small" onClick={async () => {
              if (!(await confirm({ title: `Withdraw your request to ${r.teacher_name}?`, yes: "Withdraw it", no: "Keep it" }))) return;
              try { setStudent(await api(`/api/counseling/recs/${r.id}/withdraw`, {})); toast("Request withdrawn."); } catch (e) { toast((e as Error).message, { kind: "error" }); }
            }}>Withdraw</Button> : null}
            {r.teacher_note ? <p className="cc-note">{r.teacher_note}</p> : null}
          </li>
        ))}</ul> : <p className="u-muted">You haven't asked anyone yet.</p>}
      </Sheet>
      {!s.can_request ? <Notice>Letter requests open for your class year when your counselor says so.</Notice>
        : active.filter((r: any) => r.status !== "declined").length < base.rec.max ? <RequestForm base={base} /> : null}
    </div>
  );
}

function RequestForm({ base }: { base: any }) {
  const s = base.student;
  const setStudent = useSetStudent();
  const q = useQuery<any>({ queryKey: ["/api/counseling/teachers"], staleTime: 10 * 60_000 });
  const [teacher, setTeacher] = useState("");
  const [course, setCourse] = useState("");
  const [values, setValues] = useState<Record<string, any>>({});
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  useUnsavedGuard(!!teacher && !busy);
  if (q.isPending) return <Sheet title="Ask a teacher"><Loading label="Loading your teachers from Canvas…" /></Sheet>;
  if (q.error) return <Sheet title="Ask a teacher"><Notice tone="error">{(q.error as Error).message}</Notice></Sheet>;
  const asked = new Set(s.recs.filter((r: any) => r.status !== "withdrawn").map((r: any) => r.teacher_id));
  const teachers = q.data.teachers.filter((t: any) => !asked.has(t.id));
  return (
    <Sheet title="Ask a teacher" hint={`Ask in person first, then send this. Your answers go to that teacher only, to help them write about you.${base.rec.due ? ` Ask by ${day(base.rec.due)}.` : ""}`}>
      <div className="u-stack">
        <div className="u-form-grid">
          <Labelled label="Teacher">{(id) => <Select id={id} value={teacher} onChange={(v) => { setTeacher(v); const t = teachers.find((x: any) => String(x.id) === v); setCourse(t ? t.courses.join(", ") : ""); }}
            options={[["", "Choose a teacher"], ...teachers.map((t: any) => [String(t.id), `${t.name} (${t.courses.slice(0, 2).join(", ")}${t.courses.length > 2 ? "…" : ""})`] as [string, string])]} />}</Labelled>
          <Labelled label="Class">{(id) => <TextInput id={id} value={course} onChange={setCourse} maxLength={200} placeholder="Which class or classes" />}</Labelled>
        </div>
        {base.rec.questions.map((x: any) => <QuestionInput key={x.id} q={x} value={values[x.id]} onChange={(v) => setValues({ ...values, [x.id]: v })} />)}
        {problem ? <Notice tone="error">{problem}</Notice> : null}
        <div className="u-row end"><Button variant="primary" busy={busy && "Sending…"} onClick={async () => {
          if (!teacher) { setProblem("Choose a teacher."); return; }
          setBusy(true);
          try { setStudent(await api("/api/counseling/recs", { teacher_id: teacher, course, answers: values })); toast("Sent. Your teacher will see your answers and reply in Insights."); setTeacher(""); setCourse(""); setValues({}); setProblem(""); }
          catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
        }}>Send the request</Button></div>
      </div>
    </Sheet>
  );
}

// --- Teachers -----------------------------------------------------------------------------

export function TeacherLetters({ base }: { base: any }) {
  const rows = base.letters || [];
  const todo = rows.filter((r: any) => r.status === "requested" || r.status === "accepted");
  const rest = rows.filter((r: any) => !todo.includes(r));
  if (!rows.length) return <p className="cc-lede">No letter requests.</p>;
  return (
    <div className="u-stack">
      <Asked lede="Answer each request, then mark the letter sent once it's in. Letters you've finished are below." none="You've answered every request."
        items={todo.map((r: any) => ({ key: r.id, node: <LetterCard base={base} r={r} /> }))} />
      {rest.length ? <><FullHeading hint="Letters you've sent or declined.">Finished</FullHeading>{rest.map((r: any) => <LetterCard key={r.id} base={base} r={r} />)}</> : null}
    </div>
  );
}

function LetterCard({ base, r }: { base: any; r: any }) {
  const qc = useQueryClient();
  const [note, setNote] = useState(r.teacher_note || "");
  const [busy, setBusy] = useState("");
  const act = async (status: string, label: string, done: string) => {
    if (status === "declined" && !note.trim()) { toast("Add a note for the student first: it's needed if you decline.", { kind: "error" }); return; }
    setBusy(label);
    try { qc.setQueryData([LIST], await api(`/api/counseling/students/${r.student_id}/recs/${r.id}`, { status, note })); toast(done); }
    catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  const open = r.status === "requested" || r.status === "accepted";
  return (
    <details className="u-sheet cc-letter" open={open}>
      <summary>
        <strong>{r.student_name}</strong>
        <span className="u-muted">{r.class_of ? `Class of ${r.class_of}, ` : ""}{r.course}</span>
        <RecTag base={base} s={r.status} />
        <span className="u-fine cc-letter-when">Asked {shortDate(r.requested_at)}{r.first_deadline ? `, first deadline ${day(r.first_deadline)}` : ""}</span>
      </summary>
      <div className="u-sheet-body u-stack">
        <Answers questions={r.questions || []} answers={r.answers || {}} />
        {(r.shared || []).map((f: any) => <details key={f.title} className="cc-shared"><summary>{f.title} (shared by the counselor)</summary><Answers questions={f.questions} answers={f.answers || {}} /></details>)}
        {r.status === "requested" || r.status === "declined" ? <TextArea rows={2} maxLength={1000} value={note} onChange={setNote} aria-label="Note for the student" placeholder="Note for the student (needed if you decline)" /> : null}
        <div className="u-row end">
          {r.status === "requested" ? <>
            <Button busy={busy === "no" && "Saving…"} onClick={() => act("declined", "no", "Declined. The student has been told.")}>I can't</Button>
            <Button variant="primary" busy={busy === "yes" && "Saving…"} onClick={() => act("accepted", "yes", "The student has been told you'll write it.")}>I'll write it</Button>
          </> : r.status === "accepted" ? <Button variant="primary" busy={busy === "sent" && "Saving…"} onClick={() => act("submitted", "sent", "Marked sent.")}>Mark it sent</Button>
            : <Button variant="quiet" busy={busy === "undo" && "Saving…"} onClick={() => act(r.status === "submitted" ? "accepted" : "requested", "undo", "Undone.")}>Undo</Button>}
        </div>
      </div>
    </details>
  );
}
