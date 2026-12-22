// Reviewers: the term's courses, reading and sharing one course's results,
// the term itself, and the questions for the next term.

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "../../lib/api";
import { useStored, useUnsavedGuard } from "../../lib/state";
import { Asked, FullHeading } from "../../ui/asked";
import { Button, Check, Labelled, Loading, Notice, Select, Sheet, TextArea, TextInput, plural, Help } from "../../ui/basics";
import { Up } from "../../ui/icons";
import { useConfirm } from "../../ui/overlay";
import { SidePanel, usePanel } from "../../ui/panel";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import { useSections } from "./Evals";
import { Live, LIST, Results, lastDay, tone, useTimes, Head } from "./parts";

export function useReviewTerm(base: any) {
  const [term, setTerm] = useStored("ev-term", "");
  const known = (base.terms || []).some((t: any) => t.id === term);
  return [known ? term : base.terms?.[0]?.id || "", setTerm] as const;
}

export function TermPick({ base, value, onChange, closed }: { base: any; value: string; onChange: (v: string) => void; closed?: boolean }) {
  if (!(base.terms || []).length) return null;
  return <Select auto aria-label="Term" value={value} onChange={onChange} options={base.terms.map((t: any) => [t.id, `${t.label}${closed && t.status !== "open" ? " (closed)" : ""}`] as [string, string])} />;
}

export function Review({ base }: { base: any }) {
  const [term, setTerm] = useReviewTerm(base);
  const key = `/api/evals/review${term ? `?term=${encodeURIComponent(term)}` : ""}`;
  const q = useQuery<any>({ queryKey: [key], placeholderData: keepPreviousData });
  const [panel, open] = usePanel();
  const { time, when } = useTimes(base);
  const nav = useNavigate();
  const d = q.data;
  const head = <Head kicker="Review" title="Course evaluations" actions={d?.terms?.length ? <TermPick base={d} value={d.term} onChange={setTerm} closed /> : null} />;
  if (q.isPending) return <>{head}<Loading /></>;
  if (q.error) return <>{head}<Notice tone="error">{(q.error as Error).message}</Notice></>;
  if (!d.terms.length) return <>{head}<StartTerm open onStarted={setTerm} /></>;
  const t = d.terms.find((x: any) => x.id === d.term);
  const total = d.windows.reduce((a: number, w: any) => a + w.responses, 0);
  const toReview = d.windows.filter((w: any) => w.state === "closed" && !w.approved);
  const stateText = (w: any) => w.state === "open" ? <Live>Open until {time(w.closes_at)}</Live> : w.state === "scheduled" ? <span>Opens {when(w.opens_at)}</span>
    : w.state === "closed" ? <span className="u-muted">Closed {when(w.closes_at)}</span> : <span className="u-muted">Not opened</span>;
  return (
    <>
      {head}
      {toReview.length ? <>
        <Asked lede="Read each closed course's results, then share them with the teacher. Every course this term is below."
          items={toReview.map((w: any) => ({ key: w.id, title: w.course_name, sub: `${w.teacher_name}, ${plural(w.responses, "response")}`,
            body: <Button size="small" variant="primary" onClick={() => open(`review:${w.id}`)}>Review and share</Button> }))} />
        <FullHeading>Every course this term</FullHeading>
      </> : null}
      <p className="lede-quiet">{plural(d.windows.length, "course")} opened, {plural(total, "response")}.{toReview.length ? "" : " None waiting for review."}</p>
      <Sheet flush>
        <DataTable id="ev-review" rows={d.windows} rowKey={(w: any) => w.id} selected={panel?.startsWith("review:") ? panel.slice(7) : null} onOpen={(w: any) => open(`review:${w.id}`)}
          noun={["course", "courses"]} findText={(w: any) => `${w.teacher_name} ${w.course_name}`} findLabel="Find a teacher or course"
          empty="No course has been opened yet. Teachers open their own from this page; you can open one for a teacher below."
          columns={[
            { key: "t", label: "Teacher", sort: (w: any) => w.teacher_name, render: (w: any) => w.teacher_label ? <a href={`/evals/teacher/${encodeURIComponent(w.teacher_label)}`} className="quiet-link" onClick={(e) => { e.preventDefault(); e.stopPropagation(); nav(`/evals/teacher/${encodeURIComponent(w.teacher_label)}`); }}><Hl>{w.teacher_name}</Hl></a> : <Hl>{w.teacher_name}</Hl> },
            { key: "c", label: "Course", rowHeader: true, sort: (w: any) => w.course_name, render: (w: any) => <Hl>{w.course_name}</Hl> },
            { key: "s", label: "Status", sort: (w: any) => w.state, render: stateText },
            { key: "n", label: "Responses", num: true, sort: (w: any) => w.responses, render: (w: any) => <>{w.responses}{w.enrolled ? ` of ${w.enrolled}` : ""}{w.responses && w.responses < d.small_class ? <span className="pill gap" title="Comments from very few students are easier to trace back"> few</span> : null}</> },
            { key: "r", label: "Results", sort: (w: any) => (w.approved ? 2 : w.state === "closed" ? 1 : 0), render: (w: any) => w.approved ? <span className="pill ok">Shared</span> : w.state === "closed" ? <span className="pill waiting">Ready to review</span> : <span className="u-muted">Not yet</span> },
          ]} />
      </Sheet>
      <OpenForTeacher />
      {t ? <TermBox term={t} onDeleted={() => setTerm("")} /> : null}
      <StartTerm onStarted={setTerm} />
    </>
  );
}

function TermBox({ term, onDeleted }: { term: any; onDeleted: () => void }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const closing = term.status === "open";
  const [typed, setTyped] = useState("");
  const refresh = () => qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/evals") });
  return (
    <details className="u-sheet ev-details">
      <summary className="u-sheet-h">{closing ? "Close or delete this term" : "This term is closed"}</summary>
      <div className="u-sheet-body u-stack">
        <p className="u-muted">{closing ? "When the term's evaluations are done. Results stay; you can still share them, and reopen the term later." : "Teachers can't open evaluations in it. Reopen it to let them."}</p>
        <div><Button onClick={async () => {
          if (closing && !(await confirm({ title: `Close ${term.label}?`, body: "Open evaluations stop and teachers can't open new ones.", yes: "Close it", no: "Keep it open" }))) return;
          try { await api(`/api/evals/terms/${term.id}/status`, { status: closing ? "closed" : "open" }); await refresh(); toast(closing ? "Term closed." : "Term reopened."); } catch (e) { toast((e as Error).message, { kind: "error" }); }
        }}>{closing ? `Close ${term.label}` : `Reopen ${term.label}`}</Button></div>
        <p className="u-muted term-delete">Started a term by mistake, or only for practice? Deleting it removes its courses and responses for good, here and (overnight) in BigQuery. Type DELETE to go ahead.</p>
        <div className="u-row">
          <TextInput value={typed} onChange={setTyped} aria-label="Type DELETE to delete the term" placeholder="DELETE" style={{ width: 140 }} />
          <Button variant="danger" disabled={typed !== "DELETE"} onClick={async () => {
            if (!(await confirm({ title: `Delete ${term.label} entirely?`, body: "Every course and every response in it. This can't be undone.", yes: "Delete it", no: "Keep it", danger: true }))) return;
            try { await api(`/api/evals/terms/${term.id}/delete`, {}); onDeleted(); await refresh(); toast("Term deleted."); } catch (e) { toast((e as Error).message, { kind: "error" }); }
          }}>Delete {term.label} entirely</Button>
        </div>
      </div>
    </details>
  );
}

function StartTerm({ open, onStarted }: { open?: boolean; onStarted: (id: string) => void }) {
  const qc = useQueryClient();
  const now = new Date();
  const first = now.getMonth() >= 6 ? now.getFullYear() : now.getFullYear() - 1;
  const [year, setYear] = useState(`${first}-${first + 1}`);
  const [sem, setSem] = useState(now.getMonth() >= 6 ? "Fall" : "Spring");
  const [busy, setBusy] = useState(false);
  return (
    <details className="u-sheet ev-details start-term" open={open}>
      <summary className="u-sheet-h">Start a term</summary>
      <div className="u-sheet-body u-stack">
        <p className="u-muted">Starting a term lets teachers open evaluations for their courses. It uses the questions as they are now (see Questions); later changes apply to the next term.</p>
        <div className="u-row" style={{ alignItems: "flex-end" }}>
          <Labelled label="School year">{(i) => <TextInput id={i} value={year} maxLength={9} onChange={setYear} style={{ width: 130 }} />}</Labelled>
          <Labelled label="Semester">{(i) => <Select id={i} value={sem} onChange={setSem} options={[["Fall", "Fall"], ["Spring", "Spring"]]} />}</Labelled>
          <Button variant="primary" busy={busy && "Starting…"} onClick={async () => {
            setBusy(true);
            try { const out = await api<any>("/api/evals/terms", { school_year: year, semester: sem }); onStarted(out.id); await qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/evals") }); toast("Term started."); }
            catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
          }}>Start</Button>
        </div>
      </div>
    </details>
  );
}

function OpenForTeacher() {
  const [show, setShow] = useState(false);
  return (
    <details className="u-sheet ev-details" onToggle={(e) => setShow((e.target as HTMLDetailsElement).open)}>
      <summary className="u-sheet-h">Open a course for a teacher</summary>
      <div className="u-sheet-body">{show ? <OpenForm /> : null}</div>
    </details>
  );
}

function OpenForm() {
  const qc = useQueryClient();
  const q = useQuery<any>({ queryKey: ["/api/evals/review/courses"], staleTime: 10 * 60_000 });
  const [pick, setPick] = useState("");
  const [section, setSection] = useState("");
  const [at, setAt] = useState("");
  const [mins, setMins] = useState("20");
  const [busy, setBusy] = useState(false);
  const opts: [string, string][] = (q.data?.courses || []).flatMap((c: any) => c.teachers.map((t: any) => [`${c.id}:${t.id}`, `${c.name}, ${t.name}`] as [string, string]));
  const value = pick || opts[0]?.[0] || "";
  const cid = Number(value.split(":")[0]) || undefined;
  const secs = useSections(cid).data || [];
  if (q.isPending) return <Loading label="Reading courses from Canvas…" />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message} Reading every course needs a Canvas admin role; teachers can always open their own.</Notice>;
  return (
    <div className="u-stack">
      <p className="u-muted">For a teacher who's away or asked you to. Leave the time empty to open it now. A course with more than one section can be opened for one section at a time.</p>
      <div className="u-row">
        <Select auto aria-label="Course" value={value} onChange={(v) => { setPick(v); setSection(""); }} options={opts} />
        {secs.length > 1 ? <Select auto aria-label="Which section" value={section} onChange={setSection} options={[["", "All sections"], ...secs.map((x: any) => [String(x.id), x.name] as [string, string])]} /> : null}
        <TextInput type="datetime-local" aria-label="When (empty: now)" value={at} onChange={setAt} style={{ width: 220 }} />
        <Select auto aria-label="How long" value={mins} onChange={setMins} options={[20, 45, 70, 90].map((m) => [String(m), `${m} minutes`] as [string, string])} />
        <Button busy={busy && "Opening…"} disabled={!value} onClick={async () => {
          const [c0, t0] = value.split(":").map(Number);
          const c = q.data.courses.find((x: any) => x.id === c0), t = c.teachers.find((x: any) => x.id === t0);
          const body: any = { teacher_id: t0, teacher_name: t.name, course_name: c.name, minutes: mins, start: at || undefined };
          if (section) body.section_ids = [Number(section)];
          setBusy(true);
          try { await api(`/api/evals/courses/${c0}/open`, body); await qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/evals") }); toast(at ? "Scheduled." : "Opened."); }
          catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
        }}>Open</Button>
      </div>
    </div>
  );
}

// --- One course's results, for a reviewer --------------------------------------------------

function useWindow(id: string) { return useQuery<any>({ queryKey: [`/api/evals/review/windows/${encodeURIComponent(id)}`] }); }

export function ReviewPanel({ base, id, onClose }: { base: any; id: string; onClose: () => void }) {
  const q = useWindow(id);
  const nav = useNavigate();
  const w = q.data?.window;
  return (
    <SidePanel wide kicker={w ? `${w.teacher_name}, ${q.data.term}` : "Review"} title={w?.course_name || "Loading…"} onClose={onClose}
      foot={<Button onClick={() => nav(`/evals/review/${id}`)}>Open on its own page</Button>}>
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : <WindowBody base={base} r={q.data} id={id} compact />}
    </SidePanel>
  );
}

export function ReviewWindow({ base, id }: { base: any; id: string }) {
  const q = useWindow(id);
  const w = q.data?.window;
  return (
    <>
      <Head kicker={w ? `${w.teacher_name}, ${q.data.term}` : "Review"} title={w?.course_name || "Loading…"} />
      <p className="ev-back"><Link to="/evals/review">← All courses</Link></p>
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : <WindowBody base={base} r={q.data} id={id} />}
    </>
  );
}

function WindowBody({ base, r, id, compact }: { base: any; r: any; id: string; compact?: boolean }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const nav = useNavigate();
  const { when } = useTimes(base);
  const w = r.window;
  const key = `/api/evals/review/windows/${encodeURIComponent(id)}`;
  const [note, setNote] = useState(r.review.note || "");
  const [tl, setTl] = useState(w.teacher_label);
  const [cl, setCl] = useState(w.course_label);
  const [busy, setBusy] = useState("");
  const refresh = () => qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/evals/review") || x.queryKey[0] === LIST });
  const act = async (k: string, path: string, body: object, done: string) => {
    setBusy(k);
    try { await api(path, body); await refresh(); toast(done); } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  const results = { ...r, enrolled: w.enrolled, course: w.course_label };
  const stillOpen = w.state === "open" || w.state === "scheduled";
  return (
    <div className="u-stack ev-window">
      <Sheet className={w.approved ? "decision shared" : "decision"} title={w.approved ? `Shared with ${w.teacher_name} by ${w.approved_by}, ${when(w.approved_at)}` : "Not shared with the teacher yet"}
        hint={stillOpen ? "It's still open; close it before sharing." : `The teacher sees the numbers and the comments you don't hide, without names, shuffled per question.${w.responses < 5 ? " With so few responses, comments may be easy to trace to a student." : ""}${r.catchup_until ? ` A make-up period is open until the end of ${lastDay(r.catchup_until)}; answers made up after you share join these results.` : ""}`}>
        <div className="u-stack">
          <Labelled label="Note to the teacher" wide>{(i) => <TextArea id={i} rows={2} maxLength={2000} value={note} onChange={setNote} placeholder="Optional: a note the teacher sees with the results" />}</Labelled>
          <div className="u-row">
            <Button variant="primary" disabled={stillOpen} busy={busy === "share" && "Sharing…"} onClick={() => act("share", `/api/evals/review/windows/${id}/decision`, { approve: true, note }, w.approved ? "Note updated." : `Shared with ${w.teacher_name}.`)}>{w.approved ? "Update note" : `Share results with ${w.teacher_name}`}</Button>
            {w.approved ? <Button variant="quiet" busy={busy === "stop" && "…"} onClick={() => act("stop", `/api/evals/review/windows/${id}/decision`, { approve: false }, "No longer shared.")}>Stop sharing</Button> : null}
          </div>
        </div>
      </Sheet>
      {compact ? null : (
        <details className="u-sheet ev-details">
          <summary className="u-sheet-h">In BigQuery as: {w.teacher_label}, {w.course_label}</summary>
          <div className="u-sheet-body u-stack">
            <p className="u-muted">The teacher and course columns, so these responses line up with earlier years. Remembered for this teacher and course next time.</p>
            <div className="u-row">
              <TextInput value={tl} onChange={setTl} aria-label="Teacher, as named in BigQuery" style={{ width: 200 }} />
              <TextInput value={cl} onChange={setCl} aria-label="Course, as named in BigQuery" style={{ width: 240 }} />
              <Button busy={busy === "labels" && "Saving…"} onClick={() => act("labels", `/api/evals/review/windows/${id}/labels`, { teacher_label: tl, course_label: cl }, "Saved.")}>Save</Button>
            </div>
          </div>
        </details>
      )}
      <Results r={results} opts={{ reviewer: true, window: id, refresh: key }} />
      <Responses r={r} id={id} />
      {r.reveals.length ? <details className="u-sheet ev-details"><summary className="u-sheet-h">Names revealed ({r.reveals.length})</summary>
        <ul className="u-sheet-body ev-plain">{r.reveals.map((x: any, i: number) => <li key={i}>{when(x.at)}: {x.by} revealed response {x.response.slice(1, 5)}. {x.reason}</li>)}</ul></details> : null}
      {compact ? null : (
        <details className="u-sheet ev-details danger-zone">
          <summary className="u-sheet-h">Delete this course's evaluation</summary>
          <div className="u-sheet-body u-stack">
            <p className="u-muted">For a test run or a course opened by mistake. Deletes every response ({w.responses}) here and, overnight, from BigQuery. The teacher can open it again. This can't be undone.</p>
            <div><Button variant="danger" onClick={async () => {
              if (!(await confirm({ title: `Delete ${w.course_name}'s evaluation?`, body: `And ${plural(w.responses, "response")}, for good.`, yes: "Delete it", no: "Keep it", danger: true }))) return;
              try { await api(`/api/evals/review/windows/${id}/delete`, {}); await refresh(); toast("Deleted."); nav("/evals/review"); } catch (e) { toast((e as Error).message, { kind: "error" }); }
            }}>Delete {plural(w.responses, "response")} and this evaluation</Button></div>
          </div>
        </details>
      )}
    </div>
  );
}

function Responses({ r, id }: { r: any; id: string }) {
  const scale = r.form.scale;
  const qtext: Record<string, string> = {}, ctext: Record<string, string> = {};
  r.form.sections.forEach((s: any) => { s.questions.forEach((q: any) => { qtext[q.key] = `${s.title}: ${q.text}`; }); if (s.comment_key) ctext[s.comment_key] = s.comment_label; });
  (r.form.open || []).forEach((o: any) => { ctext[o.key] = o.label; });
  return (
    <Sheet title="Each response" hint="Without names. Reveal one only when you need to follow up with a student; it's logged with your reason.">
      <ol className="resp-list">{r.responses.map((x: any) => <Response key={x.response} x={x} id={id} scale={scale} qtext={qtext} ctext={ctext} />)}</ol>
    </Sheet>
  );
}

function Response({ x, id, scale, qtext, ctext }: { x: any; id: string; scale: string[]; qtext: Record<string, string>; ctext: Record<string, string> }) {
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const [who, setWho] = useState("");
  const [open, setOpen] = useState(false);
  return (
    <li id={`resp-${x.response}`}>
      <div className="resp-h">
        <strong>Response {x.response.slice(1, 5)}</strong> <span className="u-muted">{new Date(x.submitted_at).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</span>
        {who ? <span className="who">{who}</span> : null}
        <details className="reveal" open={open} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
          <summary>Reveal name</summary>
          <div className="u-row">
            <TextInput maxLength={300} placeholder="Why you need the name" aria-label="Why you need the name" value={reason} onChange={setReason} style={{ width: 240 }} />
            <Button size="small" disabled={!reason.trim()} onClick={async () => {
              try { const out = await api<any>(`/api/evals/review/windows/${id}/reveal`, { response: x.response, reason }); setWho(`${out.name} (${out.email})`); setOpen(false); qc.invalidateQueries({ queryKey: [`/api/evals/review/windows/${encodeURIComponent(id)}`] }); }
              catch (e) { toast((e as Error).message, { kind: "error" }); }
            }}>Reveal</Button>
          </div>
        </details>
      </div>
      <div className="dots" aria-label="Answers">{Object.entries(x.answers).map(([k, v]) => <span key={k} className={`sw ${tone(scale.indexOf(v as string), scale.length)}`} title={`${qtext[k] || k}: ${v}`} />)}</div>
      {Object.entries(x.comments).map(([k, c]: [string, any]) => <p key={k} className={c.hidden ? "resp-c hidden-c" : "resp-c"}><span className="u-muted">{ctext[k] || k} </span>{c.text}</p>)}
    </li>
  );
}

// --- Questions for the next term ------------------------------------------------------------

export function Questions() {
  const q = useQuery<any>({ queryKey: ["/api/evals/form"] });
  return (
    <>
      <Head kicker="Course evaluations" title="Questions" />
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : <FormEditor form0={q.data.form} />}
    </>
  );
}

function FormEditor({ form0 }: { form0: any }) {
  const qc = useQueryClient();
  const [form, setForm] = useState<any>(() => JSON.parse(JSON.stringify(form0)));
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  useUnsavedGuard(dirty);
  const change = (fn: (f: any) => void) => { const f = JSON.parse(JSON.stringify(form)); fn(f); setForm(f); setDirty(true); };
  useEffect(() => { setForm(JSON.parse(JSON.stringify(form0))); }, [form0]);
  return (
    <div className="u-stack">
      <p className="lede-quiet"><Help text={`These are the questions for the next term you start. A term that has started keeps its own questions, so results stay comparable. Rewording a statement keeps its BigQuery column (and its history); a new statement gets a new column.`} /></p>
      <Sheet title="Introduction"><TextArea rows={5} maxLength={3000} aria-label="Introduction" value={form.intro} onChange={(v) => change((f) => { f.intro = v; })} /></Sheet>
      <Sheet title="Scale" hint="Lowest first. Changing the scale makes new answers hard to compare with earlier years.">
        <div className="u-stack">
          <div className="u-row">{form.scale.map((s: string, i: number) => <TextInput key={i} value={s} aria-label={`Scale point ${i + 1}`} className="scale-in" onChange={(v) => change((f) => { f.scale[i] = v; })} style={{ width: 150 }} />)}</div>
          <label className="u-row u-small">A section's comment is required when any answer is in the lowest
            <Select auto aria-label="How many of the lowest answers require a comment" value={String(form.comment_required_at_or_below || 0)} onChange={(v) => change((f) => { f.comment_required_at_or_below = Number(v); })} options={[0, 1, 2, 3].map((n) => [String(n), String(n)] as [string, string])} />
            points of the scale.</label>
        </div>
      </Sheet>
      {form.sections.map((s: any, si: number) => (
        <Sheet key={si} className="qsec">
          <div className="u-stack">
            <div className="u-row">
              <TextInput className="sec-title" value={s.title} aria-label="Section title" onChange={(v) => change((f) => { f.sections[si].title = v; })} style={{ flex: "1 1 260px" }} />
              <Button variant="quiet" size="small" aria-label="Move up" disabled={!si} onClick={() => change((f) => { f.sections.splice(si - 1, 0, f.sections.splice(si, 1)[0]); })}><Up /></Button>
              <Button variant="quiet" size="small" onClick={() => change((f) => { f.sections.splice(si, 1); })}>Remove section</Button>
            </div>
            <ol className="q-edit">{s.questions.map((qq: any, qi: number) => (
              <li key={qi}>
                <TextInput value={qq.text} aria-label="Statement" onChange={(v) => change((f) => { f.sections[si].questions[qi].text = v; })} />
                <span className="key" title="BigQuery column">{qq.key || "new"}</span>
                <Button variant="quiet" size="small" onClick={() => change((f) => { f.sections[si].questions.splice(qi, 1); })}>Remove</Button>
              </li>
            ))}</ol>
            <div><Button size="small" onClick={() => change((f) => { f.sections[si].questions.push({ key: "", text: "" }); })}>Add a statement</Button></div>
            <Labelled label="Comment question (empty: none)" wide>{(i) => <TextInput id={i} value={s.comment_label || ""} onChange={(v) => change((f) => { f.sections[si].comment_label = v; })} />}</Labelled>
          </div>
        </Sheet>
      ))}
      <div><Button onClick={() => change((f) => { f.sections.push({ title: "", questions: [{ key: "", text: "" }], comment_label: "" }); })}>Add a section</Button></div>
      <Sheet title="Open questions">
        <ol className="q-edit">{(form.open || []).map((o: any, oi: number) => (
          <li key={oi}>
            <TextInput value={o.label} aria-label="Question" onChange={(v) => change((f) => { f.open[oi].label = v; })} />
            <Check checked={!!o.required} onChange={(v) => change((f) => { f.open[oi].required = v; })}>Required</Check>
            <span className="key">{o.key || "new"}</span>
            <Button variant="quiet" size="small" onClick={() => change((f) => { f.open.splice(oi, 1); })}>Remove</Button>
          </li>
        ))}</ol>
        <Button size="small" onClick={() => change((f) => { f.open = f.open || []; f.open.push({ key: "", label: "", required: false }); })}>Add a question</Button>
      </Sheet>
      <div className="ev-save">{dirty ? <span className="u-muted u-small" role="status">Not saved yet.</span> : null}<Button variant="primary" disabled={!dirty} busy={busy && "Saving…"} onClick={async () => {
        setBusy(true);
        try { const out = await api<any>("/api/evals/form", { form }); qc.setQueryData(["/api/evals/form"], out); setDirty(false); toast("Saved. Terms you start from now on use these."); }
        catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
      }}>Save questions</Button></div>
    </div>
  );
}
