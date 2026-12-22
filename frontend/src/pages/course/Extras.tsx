// The course view's own-data tabs: the school's setup checklist and AI use
// disclosures (as course_setup_tab.js and ai_disclosures_tab.js).

import { useQuery, useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../lib/api";
import { Button, Check, Loading, Notice, Progress, Sheet, Tag, plural, Help } from "../../ui/basics";
import { toast } from "../../ui/toast";
import { DataTable } from "../../ui/table";

type SetupData = { on: boolean; focus?: boolean; done: number; total: number; due?: string;
  items: { id: string; title: string; help?: string; auto?: boolean; done: boolean; check?: string; ticked?: { by: string }; link?: string; required?: boolean }[] };

export function useSetup(id: string) {
  return useQuery<SetupData>({ queryKey: [`/api/course-setup/${id}`], staleTime: 60_000, retry: false });
}

export function Setup({ id, q }: { id: string; q: UseQueryResult<SetupData> }) {
  const qc = useQueryClient();
  const [checking, setChecking] = useState(false);
  if (q.isPending) return <Loading />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const p = q.data!;
  const key = [`/api/course-setup/${id}`];
  const tick = async (item: string, done: boolean) => {
    const before = p;
    qc.setQueryData(key, { ...p, done: p.done + (done ? 1 : -1), items: p.items.map((x) => (x.id === item ? { ...x, done } : x)) });
    try {
      const out = await api(`/api/course-setup/${id}/tick`, { item, done });
      qc.setQueryData(key, { ...p, ...out });
      if (done && (out as any).done >= (out as any).total) toast("Done: this course is set up.");
    } catch (e) { qc.setQueryData(key, before); toast((e as Error).message, { kind: "error" }); }
  };
  const due = p.due ? new Date(p.due + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" }) : "";
  return (
    <Sheet title={p.done >= p.total ? "This course is set up" : "Getting this course ready"}
      hint={`${p.done} of ${p.total} done${due ? `. The school asks for these by ${due}` : ""}. Insights checks the marked ones in Canvas itself; tick the rest when they're done.`}>
      <div className="u-stack">
        <div className="u-row between"><div className="u-grow"><Progress value={p.done} max={p.total} label={`${Math.round((100 * p.done) / Math.max(1, p.total))}% done`} /></div>
          <Button busy={checking && "Checking…"} onClick={async () => { setChecking(true); await qc.invalidateQueries({ queryKey: key }); setChecking(false); toast("Checked Canvas again."); }}>Check again</Button></div>
        <ol className="co-setup">
          {p.items.map((it) => (
            <li key={it.id} className={it.done ? "done" : undefined}>
              {it.auto ? <span className={"co-mark" + (it.done ? " is-done" : "")} aria-hidden="true">{it.done ? "✓" : ""}</span>
                : <input type="checkbox" className="co-tick" checked={it.done} aria-label={`${it.title} done`} onChange={(e) => tick(it.id, e.target.checked)} />}
              <div>
                <p className="co-setup-title">{it.title} {it.required === false ? <Tag>Optional</Tag> : null}</p>
                {it.help ? <p className="u-fine">{it.help}</p> : null}
                <p className="u-fine">{it.auto ? `${it.done ? "Found in Canvas: " : "Insights checks: "}${(it.check || "").toLowerCase()}` : it.ticked ? `Ticked by ${it.ticked.by}` : "You tick this one"}
                  {it.link && !it.done ? <>. <a href={it.link} target="_top">{/^https?:/.test(it.link) && !it.link.includes(`/courses/${id}`) ? "Read more" : "Do it in Canvas"}</a></> : null}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </Sheet>
  );
}

const STATE: Record<string, string> = { disclosed: "Filled in", missing: "Submitted without one", not_submitted: "Not submitted yet" };
const day = (iso?: string) => (iso ? new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "");

export function Disclosures({ id }: { id: string }) {
  const base = `/api/courses/${id}/ai-disclosures`;
  const q = useQuery<any>({ queryKey: [base], refetchInterval: 120_000 });
  const qc = useQueryClient();
  if (q.isPending) return <Loading />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const d = q.data;
  const n = d.assignments.filter((a: any) => a.required).length;
  const require = async (a: any, required: boolean, extra: Record<string, unknown> = {}) => {
    try {
      await api(base + "/require", { assignment_ids: [a.id], required, names: { [a.id]: a.name }, ...extra });
      if (!("auto_remind" in extra)) toast(`${required ? "Asking for a disclosure on " : "No longer asking on "}${a.name}.`);
      qc.invalidateQueries({ queryKey: [base] });
    } catch (e) { toast((e as Error).message, { kind: "error" }); }
  };
  return (
    <>
      <p className="co-lede"><Help text={`Students fill in the school's form at the bottom of the assignment in Canvas, and a copy goes into SpeedGrader as their comment. Choose who to remind; anyone who submits without one is ticked already.`} /></p>
      <details className="u-sheet co-pick" open={!n}>
        <summary className="u-sheet-h">{n ? `Assignments that ask for one (${n})` : "Choose assignments that ask for one"}</summary>
        <div className="u-sheet-body u-stack">
          <p className="u-hint">You can also switch it on at the bottom of an assignment's Edit page in Canvas. Students then see the school's form at the bottom of the assignment.</p>
          {d.assignments.length ? <ul className="co-pick-list">{d.assignments.map((a: any) => (
            <li key={a.id}><Check checked={a.required} onChange={(v) => require(a, v)}>{a.name}{a.due_at ? <span className="u-fine"> due {day(a.due_at)}</span> : null}</Check></li>
          ))}</ul> : <p className="u-muted">No published assignments yet.</p>}
        </div>
      </details>
      {d.required.length ? d.required.map((a: any) => <DisclosureCard key={a.id} a={a} d={d} base={base} onAuto={(v) => require(a, true, { auto_remind: v })} />)
        : <p className="u-muted">No assignments ask for one yet.</p>}
    </>
  );
}

function DisclosureCard({ a, d, base, onAuto }: { a: any; d: any; base: string; onAuto: (v: boolean) => void }) {
  const qc = useQueryClient();
  const [chosen, setChosen] = useState<Set<number>>(() => new Set(a.rows.filter((r: any) => r.state === "missing").map((r: any) => r.id)));
  const [preview, setPreview] = useState<{ subject: string; body: string; count: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const c = a.counts;
  const remind = async (confirm: boolean) => {
    setBusy(true);
    try {
      const out = await api<any>(base + "/remind", { assignment_id: a.id, student_ids: [...chosen], ...(confirm ? { confirm: true } : {}) });
      if (confirm) { toast(`Sent to ${plural(out.sent, "student")}.`); setPreview(null); qc.invalidateQueries({ queryKey: [base] }); }
      else setPreview(out);
    } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
  };
  return (
    <Sheet flush title={<a href={a.link} target="_top">{a.name}</a>}>
      <div className="u-row co-counts">
        <Tag tone="green">{c.disclosed} filled in</Tag>{c.disclosed ? <Tag>{c.used_ai} used AI</Tag> : null}
        {c.missing ? <Tag tone="amber">{c.missing} submitted without</Tag> : null}{c.not_submitted ? <Tag>{c.not_submitted} not submitted</Tag> : null}
      </div>
      <DataTable id={`ai-${a.id}`} rows={a.rows} rowKey={(r: any) => String(r.id)} noun={["student", "students"]}
        pick={{ has: (r: any) => chosen.has(r.id), disabled: (r: any) => r.state === "disclosed", label: (r: any) => `Remind ${r.name}`,
          set: (rs: any[], on: boolean) => { const s = new Set(chosen); rs.forEach((r) => (on ? s.add(r.id) : s.delete(r.id))); setChosen(s); setPreview(null); } }}
        columns={[
          { key: "name", label: "Student", rowHeader: true, sort: (r: any) => r.name, render: (r: any) => r.name },
          { key: "state", label: "Disclosure", sort: (r: any) => r.state, render: (r: any) => <Tag tone={r.state === "disclosed" ? "green" : r.state === "missing" ? "amber" : undefined}>{STATE[r.state]}</Tag> },
          { key: "wrote", label: "What they wrote", className: "u-small", render: (r: any) => !r.disclosure ? <span className="u-muted">{r.state === "missing" ? "–" : ""}</span> : r.disclosure.no_ai ? "No AI used" : (
            <details><summary>{r.disclosure.tools.map((t: any) => t.tool).join(", ")}</summary>
              <ul className="co-tools">{r.disclosure.tools.map((t: any, i: number) => <li key={i}><strong>{t.tool}:</strong> {t.use}{t.link ? <> (<a href={t.link} target="_blank" rel="noopener noreferrer">link</a>)</> : null}</li>)}</ul></details>) },
          { key: "when", label: "When", sort: (r: any) => r.disclosure?.at || r.reminded_at || "", render: (r: any) => <span className="u-fine">{r.disclosure ? `${day(r.disclosure.at)}${r.disclosure.versions > 1 ? " (changed)" : ""}` : r.reminded_at ? `Reminded ${day(r.reminded_at)}` : ""}</span> },
        ]} />
      <div className="u-sheet-foot">
        <Button disabled={!chosen.size} busy={busy && !preview} onClick={() => remind(false)}>{chosen.size ? `Remind ${plural(chosen.size, "student")}` : "Remind"}</Button>
        <Check checked={a.auto_remind} onChange={onAuto}>Remind automatically the morning after someone submits without one{d.auto_reminders ? "" : " (switched off for the school)"}</Check>
      </div>
      {preview ? (
        <div className="u-sheet-body u-stack co-preview">
          <p className="u-small u-muted">A Canvas message from you to each student (one each, so replies are private):</p>
          <div className="co-msg"><strong>{preview.subject}</strong><p>{preview.body}</p></div>
          <div className="u-row"><Button variant="primary" busy={busy && "Sending…"} onClick={() => remind(true)}>Send to {plural(preview.count, "student")}</Button>
            <Button variant="quiet" onClick={() => setPreview(null)}>Cancel</Button></div>
        </div>
      ) : null}
    </Sheet>
  );
}
