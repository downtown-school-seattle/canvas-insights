// Pieces the College counseling views share: question inputs and answers,
// the college list editor, status tags, CSV and copying.

import { useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import { api } from "../../lib/api";
import { useUnsavedGuard } from "../../lib/state";
import { Button, Select, Tag, TextArea, TextInput, cx } from "../../ui/basics";
import { toast } from "../../ui/toast";

export const LIST = "/api/counseling";
export const on = (base: any, part: string) => !base.parts || base.parts.includes(part);
export const gradeYears = (base: any) => { const s = base.senior_class; return [s, s + 1, s + 2, s + 3]; };
export const yearLabel = (base: any, y: number) => { const g = 12 - (y - base.senior_class); return `Class of ${y}${g >= 9 && g <= 12 ? ` (grade ${g})` : ""}`; };

const REC_TONE: Record<string, "amber" | "green" | "ink" | "red" | undefined> = { requested: "amber", accepted: "ink", submitted: "green", declined: "red" };
export function RecTag({ base, s }: { base: any; s: string }) { return <Tag tone={REC_TONE[s]}>{base.rec_states?.[s] || s}</Tag>; }
const STAGE_TONE: Record<string, "amber" | "green" | "ink" | "red" | undefined> = { applying: "amber", submitted: "ink", admitted: "green", enrolling: "green", denied: "red" };
export function StageTag({ s }: { s: string }) { return <Tag tone={STAGE_TONE[(s || "").toLowerCase()]}>{s}</Tag>; }

export function download(name: string, rows: unknown[][]) {
  // A cell people typed that starts like a formula (=, +, -, @) is kept as text, so it can't run in Excel or Sheets.
  const cell = (v: unknown) => { const s = String(v ?? ""); return /^[=+\-@\t\r]/.test(s) && !/^-?\d+(\.\d+)?$/.test(s) ? "'" + s : s; };
  const csv = rows.map((r) => r.map((v) => { const s = cell(v); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; }).join(",")).join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  a.download = name;
  document.body.append(a); a.click(); a.remove();
}
export async function copy(text: string, what: string) {
  try { await navigator.clipboard.writeText(text); toast(`Copied ${what}.`); } catch { toast("Your browser blocked copying.", { kind: "error" }); }
}

export type Q = { id: string; type: string; label: string; help?: string; required?: boolean; options?: string[] };

export function QuestionInput({ q, value, onChange, disabled }: { q: Q; value: any; onChange: (v: any) => void; disabled?: boolean }) {
  const id = useId();
  const grouped = q.type === "choice" || q.type === "scale" || q.type === "multi";
  const label = <>{q.label}{q.required ? <span className="cc-req" aria-label="required"> *</span> : null}</>;
  let input;
  if (q.type === "long") input = <TextArea id={id} rows={5} maxLength={6000} value={value || ""} onChange={onChange} disabled={disabled} />;
  else if (q.type === "choice" || q.type === "scale") {
    const opts = q.type === "scale" ? ["1", "2", "3", "4", "5"] : q.options || [];
    input = (
      <div className={q.type === "scale" ? "cc-scale" : "cc-choices"} role="radiogroup" aria-labelledby={`${id}-l`}>
        {opts.map((o) => <label key={o} className={cx(q.type === "scale" ? "cc-scale-opt" : "u-check", value === o && "on")}><input type="radio" name={id} checked={value === o} disabled={disabled} onChange={() => onChange(o)} /> <span>{o}</span></label>)}
      </div>
    );
  } else if (q.type === "multi") {
    const chosen = new Set<string>(Array.isArray(value) ? value : []);
    input = (
      <div className="cc-choices" role="group" aria-labelledby={`${id}-l`}>
        {(q.options || []).map((o) => <label key={o} className="u-check"><input type="checkbox" checked={chosen.has(o)} disabled={disabled}
          onChange={(e) => { const n = new Set(chosen); if (e.target.checked) n.add(o); else n.delete(o); onChange((q.options || []).filter((x) => n.has(x))); }} /> {o}</label>)}
      </div>
    );
  } else input = <TextInput id={id} type={q.type === "date" ? "date" : q.type === "number" ? "number" : "text"} maxLength={500} value={value || ""} onChange={onChange} disabled={disabled} />;
  return (
    <div className="cc-q">
      {grouped ? <p className="cc-q-label" id={`${id}-l`}>{label}</p> : <label className="cc-q-label" htmlFor={id}>{label}</label>}
      {q.help ? <p className="u-hint">{q.help}</p> : null}
      {q.type === "scale" ? <p className="u-hint">1 = not at all, 5 = very much</p> : null}
      {input}
    </div>
  );
}

export function Answers({ questions, answers }: { questions: Q[]; answers: Record<string, any> }) {
  return (
    <dl className="cc-answers">
      {questions.map((q) => {
        const v = answers?.[q.id];
        const empty = v === undefined || v === null || v === "" || (Array.isArray(v) && !v.length);
        return [<dt key={q.id + "t"}>{q.label}</dt>, <dd key={q.id + "d"} className={empty ? "u-muted" : undefined}>{empty ? "No answer" : Array.isArray(v) ? v.join(", ") : String(v)}</dd>];
      })}
    </dl>
  );
}

type College = { name: string; plan: string; deadline: string; stage: string };

/** A student's college list, kept by the student or by a counselor. */
export function CollegeEditor({ base, colleges, url, onSaved, label = "Save my list" }: { base: any; colleges: College[]; url: string; onSaved?: (out: any) => void; label?: string }) {
  const qc = useQueryClient();
  const [rows, setRows] = useState<College[]>(() => (colleges || []).map((c) => ({ ...c })));
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  useUnsavedGuard(dirty);
  const set = (i: number, patch: Partial<College>) => { setRows(rows.map((r, n) => (n === i ? { ...r, ...patch } : r))); setDirty(true); };
  const sorted = rows.map((r, i) => ({ r, i })).sort((a, b) => (a.r.deadline || "9").localeCompare(b.r.deadline || "9") || a.i - b.i);
  const save = async () => {
    setBusy(true);
    try { const out = await api(url, { colleges: rows.filter((c) => c.name.trim()) }); setDirty(false); toast("Saved."); onSaved?.(out); qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith(LIST) }); }
    catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
  };
  return (
    <div className="u-stack">
      {rows.length ? (
        <div className="cc-colleges" role="table" aria-label="Colleges">
          <div className="cc-college head" role="row">{["College", "Plan", "Deadline", "Where it stands", ""].map((t) => <span key={t} role="columnheader">{t}</span>)}</div>
          {sorted.map(({ r, i }) => {
            const late = r.deadline && r.deadline < base.today && (r.stage === "Considering" || r.stage === "Applying");
            return (
              <div key={i} role="row" className={cx("cc-college", late && "late", `st-${(r.stage || "").toLowerCase()}`)}>
                <TextInput value={r.name} maxLength={160} aria-label="College" placeholder="College or university" onChange={(v) => set(i, { name: v })} autoFocus={!r.name && i === rows.length - 1} />
                <Select value={r.plan || "Regular Decision"} aria-label="Plan" onChange={(v) => set(i, { plan: v })} options={base.plans.map((p: string) => [p, p] as [string, string])} />
                <TextInput type="date" value={r.deadline || ""} aria-label={late ? "Deadline (past)" : "Deadline"} onChange={(v) => set(i, { deadline: v })} />
                <Select value={r.stage || "Considering"} aria-label="Where it stands" onChange={(v) => set(i, { stage: v })} options={base.stages.map((p: string) => [p, p] as [string, string])} />
                <Button variant="quiet" size="small" aria-label={`Remove ${r.name || "this college"}`} onClick={() => { setRows(rows.filter((_, n) => n !== i)); setDirty(true); }}>Remove</Button>
              </div>
            );
          })}
        </div>
      ) : <p className="u-muted">No colleges yet. Add the ones you're looking at: you can change it any time.</p>}
      <div className="u-row between">
        <Button onClick={() => { setRows([...rows, { name: "", plan: "Regular Decision", deadline: "", stage: "Considering" }]); setDirty(true); }}>Add a college</Button>
        <span className="u-row">{dirty ? <span className="u-muted u-small" role="status">Not saved yet.</span> : null}<Button variant="primary" disabled={!dirty} busy={busy && "Saving…"} onClick={save}>{label}</Button></span>
      </div>
      {rows.some((r) => r.deadline && r.deadline < base.today && (r.stage === "Considering" || r.stage === "Applying")) ? <p className="u-fine">Shaded rows are past their deadline but not marked sent.</p> : null}
    </div>
  );
}
