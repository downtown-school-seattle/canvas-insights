// Settings' shared pieces: a section, the footer that saves a part as it's
// changed, number fields, lists of short text, and people pickers.

import { useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useId, useRef, useState } from "react";
import { api } from "../../lib/api";
import { Button, Help } from "../../ui/basics";
import { PersonSearch } from "../../ui/pick";
import { toast } from "../../ui/toast";

export const KEY = "/api/settings";
export const SetCtx = createContext<{ data: any }>(null as any);
export const useSet = () => useContext(SetCtx);
export const copy = <T,>(v: T): T => JSON.parse(JSON.stringify(v));
export const when = (iso: string) => new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
export const slug = (t: string) => `sec-${t.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")}`;

export function Section({ title, hint, children, id }: { title: string; hint?: React.ReactNode; children?: React.ReactNode; id?: string }) {
  return <section className="sheet pad" id={id || slug(title)}><h2 className="sheet-h">{title}</h2>{hint ? <p className="muted">{typeof hint === "string" ? <Help text={hint} /> : hint}</p> : null}{children}</section>;
}

/** Merge a saved area and the history into the page's data. */
export function useMerge() {
  const qc = useQueryClient();
  return (out: any) => qc.setQueryData([KEY], (d: any) => d && ({
    ...d, history: out.history ?? d.history,
    areas: out.area ? d.areas.map((a: any) => (a.key === out.area.key ? { ...a, ...out.area } : a)) : d.areas,
  }));
}

// Settings save themselves: a moment after the last change, or when the
// page is left. The footer says what was saved.
const pending = new Set<() => void>();
if (typeof window !== "undefined") {
  const flush = () => pending.forEach((f) => f());
  window.addEventListener("pagehide", flush);
  document.addEventListener("visibilitychange", () => { if (document.hidden) flush(); });
}

export function AutoSave({ area, values, onSaved }: { area: string; values: unknown; onSaved?: () => void }) {
  const merge = useMerge();
  const sig = JSON.stringify(values);
  const last = useRef(sig);
  const latest = useRef({ sig, values });
  latest.current = { sig, values };
  const [msg, setMsg] = useState<{ text: string; tone?: "ok" | "error" }>({ text: "Changes save as you make them." });
  const busy = useRef(false);
  const again = useRef(false);
  const save = useRef<(now?: boolean) => Promise<void>>(async () => {});
  save.current = async (now = false) => {
    const { sig: s, values: v } = latest.current;
    pending.delete(flushNow);
    if (s === last.current) return;
    if (busy.current) { again.current = true; return; }
    busy.current = true;
    setMsg({ text: "Saving…" });
    try {
      const out = await api<any>(`/api/settings/${area}`, { values: v }, { keepalive: now });
      last.current = s;
      merge(out);
      onSaved?.();
      setMsg({ text: out.changed?.length ? `Saved: ${out.changed.join(", ")}.` : "Saved.", tone: "ok" });
    } catch (e) {
      setMsg({ text: `${(e as Error).message.replace(/([^.!?])$/, "$1.")} Change it to try again.`, tone: "error" });
    }
    busy.current = false;
    if (again.current) { again.current = false; save.current(); }
  };
  const flushNow = useRef(() => save.current(true)).current;
  useEffect(() => {
    if (sig === last.current) return;
    pending.add(flushNow);
    setMsg({ text: "Saves in a moment." });
    const t = setTimeout(() => save.current(), 1200);
    return () => clearTimeout(t);
  }, [sig, flushNow]);
  useEffect(() => () => { if (latest.current.sig !== last.current) save.current(true); pending.delete(flushNow); }, [flushNow]);
  return <div className="save-bar autosave"><p className={`status${msg.tone ? ` ${msg.tone}` : ""}`} role="status">{msg.text}</p></div>;
}

export function NumberField({ f, value, onChange, unit, hint }: { f: any; value: any; onChange: (v: string) => void; unit?: string; hint?: string }) {
  const id = useId();
  return (
    <div className="field num-field">
      <label htmlFor={id}>{f.label}</label>
      {hint ? <p className="hint">{hint}</p> : null}
      <span className="with-unit"><input type="number" id={id} step="any" value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} />{unit ? <span className="muted">{unit}</span> : null}</span>
      {f.changed ? <p className="hint">Changed here. The settings file says {f.default}{unit ? ` ${unit}` : ""}.</p> : null}
    </div>
  );
}

export function TextRows({ label, hint, list, onChange, placeholder }: { label: string; hint?: string; list: string[]; onChange: (l: string[]) => void; placeholder?: string }) {
  const box = useRef<HTMLDivElement>(null);
  const [focusLast, setFocusLast] = useState(false);
  useEffect(() => { if (focusLast) { box.current?.querySelector<HTMLInputElement>(".simple-row:last-child input")?.focus(); setFocusLast(false); } }, [focusLast]);
  return (
    <fieldset className="field">
      <legend>{label}</legend>
      {hint ? <p className="hint">{hint}</p> : null}
      <div className="list-rows" ref={box}>{list.map((v, i) => (
        <div key={i} className="simple-row">
          <input type="text" value={v} aria-label={`${label} ${i + 1}`} placeholder={placeholder} maxLength={200} onChange={(e) => onChange(list.map((x, j) => (j === i ? e.target.value : x)))} />
          <Button variant="quiet" onClick={() => onChange(list.filter((_x, j) => j !== i))}>Remove</Button>
        </div>
      ))}</div>
      <p><Button onClick={() => { onChange([...list, ""]); setFocusLast(true); }}>Add</Button></p>
    </fieldset>
  );
}

/** People for one list: anyone who can name them adds or removes, and it saves at once, with Undo. */
export function PeopleBlock({ k, title, hint, current }: { k: string; title: string; hint: string; current: any[] }) {
  const { data } = useSet();
  const merge = useMerge();
  const qc = useQueryClient();
  const [people, setPeople] = useState<any[]>(() => current.map((p) => ({ ...p })));
  const [msg, setMsg] = useState<{ text: string; tone?: string }>({ text: "Changes save as you make them." });
  const save = async (next: any[], before: any[]) => {
    setPeople(next);
    setMsg({ text: "Saving…" });
    try {
      merge(await api<any>(`/api/settings/${k}/editors`, { people: next }));
      if (k === "advisors") qc.invalidateQueries({ queryKey: ["/api/planner/advisees"] });
      setMsg({ text: "Saved.", tone: "ok" });
      toast(`Saved: ${title}.`, { undo: async () => {
        try { merge(await api<any>(`/api/settings/${k}/editors`, { people: before })); setPeople(before); toast("Put back."); }
        catch (e) { toast((e as Error).message, { kind: "error" }); }
      } });
    } catch (e) { setPeople(before); setMsg({ text: (e as Error).message, tone: "error" }); }
  };
  return (
    <section className="sheet pad" id={`people-${k}`}>
      <h2 className="sheet-h">{title}</h2>
      <p className="muted"><Help text={hint} /></p>
      {data.admin ? <>
        <ul className="people-chips">{people.length ? people.map((p) => <li key={p.id}>{p.name || `Canvas user ${p.id}`}
          <button className="chip-x" type="button" aria-label={`Remove ${p.name || p.id}`} onClick={() => save(people.filter((x) => x.id !== p.id), people)}>×</button></li>)
          : <li className="muted none">No one yet</li>}</ul>
        <div className="set-person"><PersonSearch endpoint="/api/people" listKey="people" label="Add someone" placeholder="Type a name" value={null}
          none="No one found. People who aren't Canvas admins appear here once they've opened Insights from Canvas."
          onChange={(p) => { if (p && !people.some((x) => x.id === p.id)) save([...people, { id: p.id, name: p.name }], people); }} /></div>
        <div className="form-foot autosave-people"><p className={`status${msg.tone ? ` ${msg.tone}` : ""}`} role="status">{msg.text}</p></div>
      </> : current.length ? <ul className="plain">{current.map((e) => <li key={e.id}>{e.name}</li>)}</ul> : <p className="muted">Only Canvas admins.</p>}
    </section>
  );
}

/** A checkbox with its words, as the classic page lays them out. */
export function Tick({ checked, onChange, children, hint }: { checked: boolean; onChange: (v: boolean) => void; children: React.ReactNode; hint?: string }) {
  // One piece of text beside the box, the help under the label (not a third column).
  return <label className="check"><input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
    <span className="tick-text">{children}{hint ? <span className="hint tick-hint">{hint}</span> : null}</span></label>;
}

export function Text({ label, hint, value, onChange, mono, ...rest }: { label: string; hint?: React.ReactNode; value: string; onChange: (v: string) => void; mono?: boolean } & Omit<React.InputHTMLAttributes<HTMLInputElement>, "onChange" | "value">) {
  const id = useId();
  return <div className="field"><label htmlFor={id}>{label}</label>{hint ? <p className="hint">{hint}</p> : null}
    <input id={id} type="text" className={mono ? "mono" : undefined} value={value ?? ""} onChange={(e) => onChange(e.target.value)} {...rest} /></div>;
}
