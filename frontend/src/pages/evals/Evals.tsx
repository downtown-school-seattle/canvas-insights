// Course evaluations: students answer in class; teachers open them and read
// their results once a reviewer shares them; reviewers read, share and look
// across the faculty. As the classic page (evals.js), whose styles it keeps.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { api } from "../../lib/api";
import { useUnsavedGuard } from "../../lib/state";
import { remember } from "../../shell/Find";
import { Button, Loading, Notice, Select, Sheet, TextInput, cx, plural } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { usePanel, WithPanel } from "../../ui/panel";
import { toast } from "../../ui/toast";
import { Comments as AllComments, Earlier, EarlierOne, Faculty, Missing, Teacher, Teachers } from "./Insight";
import { Live, LIST, Results, lastDay, useTimes, EvTabs, Head } from "./parts";
import { Questions, Review, ReviewPanel, ReviewWindow } from "./Review";
import "./evals-classic.css";
import "./evals.css";
import { appName } from "../../lib/boot";

export default function Evals() {
  const q = useQuery<any>({ queryKey: [LIST], staleTime: 30_000 });
  const { a = "", b = "" } = useParams();
  const loc = useLocation();
  const nav = useNavigate();
  const [panel, , close] = usePanel();
  useEffect(() => { document.title = `Course evaluations · ${appName()}`; remember("Course evaluations"); }, []);
  // Links from before: #answer/x, #review/x, #teacher/Name.
  useEffect(() => { const h = loc.hash.slice(1); if (h) nav(`/evals/${h}`, { replace: true }); }, [loc.hash, nav]);
  // Keep the "answered" counts fresh while one of your courses is open.
  const anyOpen = (q.data?.teaching || []).some((c: any) => c.window?.state === "open");
  const qc = useQueryClient();
  useEffect(() => {
    if (!anyOpen) return;
    const t = setInterval(() => qc.invalidateQueries({ queryKey: [LIST] }), 20_000);
    return () => clearInterval(t);
  }, [anyOpen, qc]);
  if (q.isPending) return <div className="ev-page"><Head kicker="Course evaluations" title="Course evaluations" /><Loading /></div>;
  if (q.error) return <div className="ev-page"><Head kicker="Course evaluations" title="Course evaluations" /><Notice tone="error">{(q.error as Error).message}</Notice></div>;
  const base = q.data;
  const reviewer = !!base.me.reviewer;
  const tabs: [string, string][] = [];
  if (base.to_answer.length || base.answered.length || base.teaching.length || base.results.length || !reviewer) tabs.push(["", base.teaching.length ? "My courses" : "Evaluate"]);
  if (reviewer) tabs.push(["review", "Review"], ["missing", "Not done yet"], ["faculty", "Faculty"], ["teachers", "Teachers"], ["comments", "Comments"], ["earlier", "Earlier terms"], ["questions", "Questions"]);
  const cur = a === "teacher" ? "teachers" : ["answer", "results", "past"].includes(a) ? "" : (tabs.find((t) => t[0] === a) || tabs[0])[0];
  const r = reviewer;
  let body: React.ReactNode;
  if (a === "answer" && b) body = <Answer key={b} base={base} id={b} />;
  else if (a === "results" && b) body = <MyResults base={base} id={b} />;
  else if (a === "past" && b) body = <MyResults base={base} id={b} past />;
  else if (r && a === "earlier" && b) body = <EarlierOne base={base} id={b} />;
  else if (r && cur === "earlier") body = <Earlier />;
  else if (r && a === "teacher" && b) body = <Teacher label={b} />;
  else if (r && cur === "teachers") body = <Teachers />;
  else if (r && cur === "faculty") body = <Faculty />;
  else if (r && cur === "missing") body = <Missing base={base} />;
  else if (r && a === "review" && b) body = <ReviewWindow base={base} id={b} />;
  else if (r && cur === "review") body = <Review base={base} />;
  else if (r && cur === "comments") body = <AllComments base={base} />;
  else if (r && cur === "questions") body = <Questions />;
  else body = <Home base={base} />;
  const wid = panel?.startsWith("review:") ? panel.slice(7) : null;
  return (
    <div className="ev-page">
      <div className="evals">
        <WithPanel panel={wid && r ? <ReviewPanel key={wid} base={base} id={wid} onClose={close} /> : null}>
          <EvTabs.Provider value={a === "answer" ? null : { tabs, cur }}>{body}</EvTabs.Provider>
        </WithPanel>
      </div>
    </div>
  );
}

// --- Students and teachers ------------------------------------------------------------

function Home({ base }: { base: any }) {
  const { when } = useTimes(base);
  const inClass = base.to_answer.filter((w: any) => !w.makeup), makeup = base.to_answer.filter((w: any) => w.makeup);
  const nothing = !base.to_answer.length && !base.answered.length && !base.teaching.length && !base.results.length;
  return (
    <>
      <Head kicker={base.school || "Course evaluations"} title="Course evaluations" />
      {makeup.length ? (
        <Sheet tone="ask" title="Missed in class: finish these" hint={`These closed before you answered. You can still answer each one once, by the end of ${lastDay(makeup[0].closes_at)}.`}>
          <ul className="evals-open">{makeup.map((w: any) => <li key={w.window}><div><strong>{w.course}</strong> <span className="u-muted">{w.teacher}</span></div>
            <span className="u-muted">By {lastDay(w.closes_at)}</span><Link className="u-btn primary" to={`/evals/answer/${w.window}`}>Evaluate</Link></li>)}</ul>
        </Sheet>
      ) : null}
      {inClass.length ? (
        <Sheet tone="ask" title="Open for you now">
          <ul className="evals-open">{inClass.map((w: any) => <li key={w.window}><div><strong>{w.course}</strong> <span className="u-muted">{w.teacher}</span></div>
            <span className="u-muted">Open until {when(w.closes_at)}</span><Link className="u-btn primary" to={`/evals/answer/${w.window}`}>Evaluate</Link></li>)}</ul>
        </Sheet>
      ) : null}
      {base.answered.length ? <Sheet title="Done"><ul className="ev-plain">{base.answered.map((w: any, i: number) => <li key={i}>✓ {w.course}, {w.teacher}</li>)}</ul></Sheet> : null}
      <Teaching base={base} />
      {base.results.length ? (
        <Sheet title="Your results">
          <ul className="ev-plain">{base.results.map((r: any, i: number) => <li key={i}><Link to={r.history ? `/evals/past/${r.history}` : `/evals/results/${r.window}`}>{r.course}</Link> <span className="u-muted">{r.term}</span>{r.earlier ? <span className="u-muted"> (earlier form)</span> : null}</li>)}</ul>
        </Sheet>
      ) : null}
      {nothing ? <p className="u-muted">{base.me.reviewer ? "Nothing of your own here. See Review." : "No course evaluations are open for you right now. Your teacher will tell you when to open one."}</p> : null}
    </>
  );
}

// Canvas sections per course, read once: a course with more than one can be opened one section at a time.
export function useSections(courseId?: number) {
  return useQuery<any[]>({ queryKey: [`/api/evals/courses/${courseId}/sections`], enabled: !!courseId, staleTime: 30 * 60_000,
    queryFn: async () => { try { return (await api<any>(`/api/evals/courses/${courseId}/sections`)).sections || []; } catch { return []; } } });
}

function Teaching({ base }: { base: any }) {
  if (!base.teaching.length) return null;
  const t = base.term;
  return (
    <Sheet title={t ? `Your courses, ${t.label}` : "Your courses"} hint={t ? "Open an evaluation in class: students answer in Insights while it's open, once each. You'll see how many have answered, never who or what. Results come to you after a reviewer reads them." : "Course evaluations haven't started this term. They'll appear here when they do."}>
      {t ? <ul className="course-evals">{base.teaching.map((c: any) => <CourseRow key={c.course_id} base={base} c={c} />)}</ul> : null}
    </Sheet>
  );
}

function CourseRow({ base, c }: { base: any; c: any }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const { time, when } = useTimes(base);
  const secs = useSections(base.term ? c.course_id : undefined).data || [];
  const [minutes, setMinutes] = useState("20");
  const [section, setSection] = useState("");
  const [at, setAt] = useState("");
  const [atMins, setAtMins] = useState("70");
  const [busy, setBusy] = useState("");
  const w = c.window;
  const act = async (k: string, path: string, body: object, done?: string) => {
    setBusy(k);
    try { await api(path, body); await qc.invalidateQueries({ queryKey: [LIST] }); if (done) toast(done); } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  const open = (body: object) => act("open", `/api/evals/courses/${c.course_id}/open`, section ? { ...body, section_ids: [Number(section)] } : body, "Opened.");
  const picker = secs.length > 1 ? <Select auto aria-label="Which section" value={section} onChange={setSection} options={[["", "All sections"], ...secs.map((x: any) => [String(x.id), x.name] as [string, string])]} /> : null;
  const mins = <Select auto aria-label="How long it stays open" value={minutes} onChange={setMinutes} options={[10, 15, 20, 30, 45, 60, 90].map((m) => [String(m), `${m} minutes`] as [string, string])} />;
  const openNow = <Button variant="primary" busy={busy === "open" && "Opening…"} onClick={() => open({ minutes })}>Open now</Button>;
  const schedule = (
    <details className="schedule"><summary>Schedule</summary>
      <div className="u-row" style={{ marginTop: 8 }}>
        <TextInput type="datetime-local" aria-label="When it opens" value={at} onChange={setAt} style={{ width: 220 }} />
        <Select auto aria-label="How long it stays open" value={atMins} onChange={setAtMins} options={[20, 45, 70, 90, 120].map((m) => [String(m), `${m} minutes`] as [string, string])} />
        <Button disabled={!at} onClick={() => open({ start: at, minutes: atMins })}>Schedule it</Button>
      </div>
    </details>
  );
  const close = (label: string, sid?: number) => <Button variant={sid ? "quiet" : "default"} size={sid ? "small" : undefined} busy={busy === `close${sid || ""}` && "…"}
    onClick={() => act(`close${sid || ""}`, `/api/evals/windows/${w.id}/close`, sid ? { section_id: sid } : {}, label === "Cancel" ? "Cancelled." : "Closed.")}>{label}</Button>;
  const results = <Link className="u-btn primary" to={`/evals/results/${w?.id}`}>See results</Link>;
  let state: React.ReactNode, actions: React.ReactNode[];
  const bySection = w?.sections?.length;
  if (bySection) {
    state = <span><strong>{w.responses}{w.enrolled ? ` of ${w.enrolled}` : ""}</strong> answered, by section:</span>;
    actions = w.approved ? [results] : [picker, mins, openNow, schedule];
  } else if (!w || w.state === "not_opened") {
    state = <span className="u-muted">Not opened yet</span>;
    actions = [picker, mins, openNow, schedule];
  } else if (w.state === "scheduled") {
    state = <span>Opens <strong>{when(w.opens_at)}</strong> until {time(w.closes_at)}</span>;
    actions = [close("Cancel")];
  } else if (w.state === "open") {
    state = <Live>Open until {time(w.closes_at)}. <strong>{w.responses}{w.enrolled ? ` of ${w.enrolled}` : ""}</strong> answered</Live>;
    actions = [close("Close now")];
  } else {
    state = <span>Closed. {plural(w.responses, "response")}{w.enrolled ? ` from ${w.enrolled} students` : ""}. {w.approved ? <strong>Results shared</strong> : <span className="u-muted">Waiting for a reviewer</span>}</span>;
    actions = w.approved ? [results] : [picker, mins, <Button key="again" busy={busy === "open" && "Opening…"} onClick={() => open({ minutes })}>Open again</Button>];
  }
  if (w && w.state !== "not_opened" && !w.responses && !w.approved) {
    // Opened by mistake and nobody answered: take it back completely.
    actions.push(<Button key="rm" variant="quiet" title="Opened by mistake? Remove it; nobody has answered." onClick={async () => {
      if (await confirm({ title: "Remove this evaluation?", body: "Nobody has answered it yet.", yes: "Remove it", no: "Keep it" })) act("rm", `/api/evals/windows/${w.id}/cancel`, {}, "Removed.");
    }}>Remove</Button>);
  }
  const whole = bySection ? w.responses - w.sections.reduce((n: number, x: any) => n + x.responses, 0) : 0;
  return (
    <li className={cx(w?.state === "open" && "is-open")}>
      <div className="ce-name">
        <strong>{c.course}</strong> {state}
        {bySection ? <ul className="ce-sections">
          {w.sections.map((x: any) => (
            <li key={x.id} className={cx(x.state === "open" && "is-open")}>
              <strong>{x.name}</strong>{" "}
              {x.state === "open" ? <Live>open until {time(x.closes_at)}, </Live> : x.state === "scheduled" ? <span>opens {when(x.opens_at)}, </span> : <span className="u-muted">closed, </span>}
              {x.responses}{x.enrolled ? ` of ${x.enrolled}` : ""} answered{" "}
              {x.state === "open" ? close("Close", x.id) : x.state === "scheduled" ? close("Cancel", x.id) : null}
            </li>
          ))}
          {whole > 0 ? <li className="u-muted">{plural(whole, "student")} answered while it was open to all sections</li> : null}
        </ul> : null}
      </div>
      <div className="ce-actions">{actions.map((x, i) => <span key={i} className="ce-act">{x}</span>)}</div>
    </li>
  );
}

// --- Answering --------------------------------------------------------------------------

function Answer({ base, id }: { base: any; id: string }) {
  const q = useQuery<any>({ queryKey: [`/api/evals/windows/${encodeURIComponent(id)}/form`], staleTime: Infinity });
  const qc = useQueryClient();
  const { when } = useTimes(base);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [comments, setComments] = useState<Record<string, string>>({});
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  useUnsavedGuard(!done && (Object.keys(answers).length > 0 || Object.values(comments).some((v) => v.trim())));
  const f = q.data;
  const form = f?.form;
  const floor = form?.comment_required_at_or_below || 0;
  const low = useMemo(() => (s: any) => s.questions.some((x: any) => answers[x.key] && form.scale.indexOf(answers[x.key]) + 1 <= floor), [answers, form, floor]);
  if (q.isPending) return <><Head kicker="Course evaluation" title="Course evaluation" /><Loading /></>;
  if (q.error) return <><Head kicker="Course evaluation" title="Course evaluation" /><p className="ev-back"><Link to="/evals">← Back</Link></p><Notice tone="error">{(q.error as Error).message}</Notice></>;
  if (done) {
    const more = (qc.getQueryData<any>([LIST])?.to_answer || []).length;
    return (
      <>
        <Head kicker={`Course evaluation, ${f.teacher}`} title={f.course} />
        <Sheet className="thanks"><h2>Thank you</h2><p>Your evaluation of {f.course} is in. Your teacher won't see your name.</p>
          <p>{more ? <Link className="u-btn primary" to="/evals">{plural(more, "more course")} to evaluate</Link> : <Link to="/evals">Done</Link>}</p></Sheet>
      </>
    );
  }
  const submit = async () => {
    for (const s of form.sections) {
      if (s.questions.find((x: any) => !answers[x.key])) { setErr(`Answer every statement in ${s.title}.`); document.getElementById(`s-${s.key}`)?.scrollIntoView({ behavior: "smooth" }); return; }
      if (s.comment_key && low(s) && !(comments[s.comment_key] || "").trim()) { setErr(`${s.title}: you disagreed with something here, so say a little about why.`); document.getElementById(`c-${s.key}`)?.focus(); return; }
    }
    for (const o of form.open || []) if (o.required && !(comments[o.key] || "").trim()) { setErr(`Answer “${o.label.slice(0, 80)}”.`); document.getElementById(`o-${o.key}`)?.focus(); return; }
    setBusy(true);
    try {
      await api(`/api/evals/windows/${encodeURIComponent(id)}/responses`, { answers, comments });
      await qc.invalidateQueries({ queryKey: [LIST] });
      setDone(true);
      window.scrollTo(0, 0);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <>
      <Head kicker={`Course evaluation, ${f.teacher}`} title={f.course} />
      <p className="ev-back"><Link to="/evals">← Back</Link></p>
      <section className="intro"><p>{form.intro}</p><p className="u-muted">Open until {when(f.closes_at)}.</p></section>
      {form.sections.map((s: any, si: number) => (
        <fieldset key={s.key} className="u-sheet esec" id={`s-${s.key}`}>
          <legend className="u-sheet-h"><span className="step">{si + 1} of {form.sections.length}</span>{s.title}</legend>
          <div className="u-sheet-body">
            <div className="likert">
              <div className="likert-head" aria-hidden="true"><span />{form.scale.map((x: string) => <span key={x}>{x}</span>)}</div>
              {s.questions.map((qq: any) => (
                <div key={qq.key} className="likert-row" role="radiogroup" aria-label={qq.text}>
                  <span className="likert-q">{qq.text}</span>
                  {form.scale.map((x: string, i: number) => (
                    <label key={x} className="likert-opt" htmlFor={`${qq.key}-${i}`}>
                      <input type="radio" name={qq.key} id={`${qq.key}-${i}`} value={x} checked={answers[qq.key] === x} onChange={() => setAnswers({ ...answers, [qq.key]: x })} />
                      <span className="likert-l">{x}</span>
                    </label>
                  ))}
                </div>
              ))}
            </div>
            {s.comment_key ? <div className="field">
              <label htmlFor={`c-${s.key}`}>{s.comment_label}</label>
              {low(s) ? <p className="hint need">You disagreed with something here, so please say a little about why.</p> : null}
              <textarea className="u-input" id={`c-${s.key}`} rows={3} maxLength={4000} required={low(s)} value={comments[s.comment_key] || ""} onChange={(e) => setComments({ ...comments, [s.comment_key]: e.target.value })} />
            </div> : null}
          </div>
        </fieldset>
      ))}
      {(form.open || []).length ? (
        <fieldset className="u-sheet esec"><legend className="u-sheet-h">In your own words</legend>
          <div className="u-sheet-body u-stack">{form.open.map((o: any) => (
            <div key={o.key} className="field"><label htmlFor={`o-${o.key}`}>{o.label}{o.required ? "" : " (optional)"}</label>
              <textarea className="u-input" id={`o-${o.key}`} rows={4} maxLength={4000} value={comments[o.key] || ""} onChange={(e) => setComments({ ...comments, [o.key]: e.target.value })} /></div>
          ))}</div>
        </fieldset>
      ) : null}
      {err ? <Notice tone="error">{err}</Notice> : null}
      <div className="send"><Button variant="primary" className="big" busy={busy && "Sending…"} onClick={submit}>Send my evaluation</Button></div>
    </>
  );
}

// --- A teacher's results ------------------------------------------------------------

function MyResults({ id, past }: { base: any; id: string; past?: boolean }) {
  const q = useQuery<any>({ queryKey: [past ? `/api/evals/results/history/${encodeURIComponent(id)}` : `/api/evals/results/${encodeURIComponent(id)}`] });
  const r = q.data;
  return (
    <>
      <Head kicker={r ? `${r.term}, your results` : "Your results"} title={r?.course || "Loading…"} />
      <p className="ev-back"><Link to="/evals">← All your courses</Link></p>
      {q.isPending ? <Loading label="Loading your results…" /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : <>
        <p className="lede-quiet">{past ? "From the course evaluation form the school used before Insights. Without names; comments are in no particular order." : "What your students said, without names. Comments are in no particular order, and each question's are shuffled separately."}</p>
        <Results r={r} />
      </>}
    </>
  );
}
