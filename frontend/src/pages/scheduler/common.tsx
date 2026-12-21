// Pieces the Scheduler's views share.

import { useState, type ReactNode } from "react";
import { Button, Chips, Select } from "../../ui/basics";
import { toast } from "../../ui/toast";
import { useSched, type Block, type Request } from "./data";

export const blockText = (b: Block) => b.name + (b.day ? ` (${b.day})` : "");
export const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x));

/** Save parts of the setup: save({courses}) → true when saved. */
export function useSaveParts() {
  const { send } = useSched();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const save = async (changes: Record<string, unknown>, done = "Saved.") => {
    setSaving(true);
    setError("");
    try {
      await send("/api/scheduler/setup", { changes });
      toast(done);
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setSaving(false);
    }
  };
  return { save, saving, error, setError };
}

export function BlockPicks({ chosen, onChange, label }: { chosen: string[] | undefined; onChange: (v: string[]) => void; label: string }) {
  const { D } = useSched();
  return <Chips items={D.setup.blocks} chosen={chosen} onChange={onChange} label={label} text={blockText} />;
}

/** Several courses, as chips with a select to add one. */
export function CoursePicker({ chosen, onChange, label = "Add a course…" }: { chosen: string[]; onChange: (v: string[]) => void; label?: string }) {
  const { D, names } = useSched();
  const left = D.setup.courses.filter((c) => !chosen.includes(c.id));
  return (
    <div className="u-chips">
      {chosen.map((id) => (
        <span key={id} className="u-chip" data-on="false">{names.course(id)}
          <button type="button" className="u-x" aria-label={`Remove ${names.course(id)}`} onClick={() => onChange(chosen.filter((x) => x !== id))}>×</button>
        </span>
      ))}
      <Select auto value="" aria-label={label} onChange={(v) => { if (v) onChange([...chosen, v]); }}
        options={[["", label], ...left.map((c) => [c.id, `${c.name} (${c.code})`] as const)]} />
    </div>
  );
}

/** A student's (or a grade's usual) requests, most important first. */
export function RequestsEditor({ value, onChange }: { value: Request[]; onChange: (v: Request[]) => void }) {
  const { D, names } = useSched();
  const set = (i: number, r: Partial<Request>) => onChange(value.map((x, n) => (n === i ? { ...x, ...r } : x)));
  const move = (i: number, d: number) => {
    const j = i + d;
    if (j < 0 || j >= value.length) return;
    const n = value.slice();
    [n[i], n[j]] = [n[j], n[i]];
    onChange(n);
  };
  return (
    <div className="sc-reqs">
      {value.map((r, i) => (
        <div key={r.course} className="sc-req">
          <span className="sc-req-n u-fine">{i + 1}</span>
          <strong className="sc-req-course">{names.course(r.course)}</strong>
          <label className="u-check u-small"><input type="checkbox" checked={r.required} onChange={(e) => set(i, { required: e.target.checked })} /> Required</label>
          <span className="u-fine">or else</span>
          <CoursePicker chosen={r.alternates} onChange={(v) => set(i, { alternates: v })} label="Add an alternate…" />
          <span className="u-row" style={{ marginLeft: "auto", gap: 2 }}>
            <Button variant="quiet" size="small" icon aria-label={`Move ${names.course(r.course)} up`} disabled={!i} onClick={() => move(i, -1)}>↑</Button>
            <Button variant="quiet" size="small" icon aria-label={`Move ${names.course(r.course)} down`} disabled={i === value.length - 1} onClick={() => move(i, 1)}>↓</Button>
            <Button variant="quiet" size="small" aria-label={`Remove ${names.course(r.course)}`} onClick={() => onChange(value.filter((_, n) => n !== i))}>Remove</Button>
          </span>
        </div>
      ))}
      <Select auto value="" aria-label="Add a request" onChange={(v) => { if (v) onChange([...value, { course: v, required: true, alternates: [] }]); }}
        options={[["", "Add a course…"], ...D.setup.courses.filter((c) => !value.some((r) => r.course === c.id)).map((c) => [c.id, `${c.name} (${c.code})`] as const)]} />
    </div>
  );
}

export function Locked({ children }: { children: ReactNode }) {
  const { locked } = useSched();
  return locked ? <fieldset disabled className="sc-locked">{children}</fieldset> : <>{children}</>;
}
