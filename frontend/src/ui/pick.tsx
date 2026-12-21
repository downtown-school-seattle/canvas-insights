// Two small pickers several pages share: a segmented choice (one of a few,
// as radio buttons) and a search-as-you-type person finder.

import { useEffect, useId, useRef, useState } from "react";
import { api } from "../lib/api";
import { Button, cx } from "./basics";

export function Segmented<T extends string>({ value, onChange, options, label, small }: {
  value: T | "" | undefined; onChange: (v: T) => void; options: readonly (readonly [T, string])[]; label: string; small?: boolean;
}) {
  const name = useId();
  return (
    <div className={cx("u-seg", small && "small")} role="radiogroup" aria-label={label}>
      {options.map(([v, t]) => (
        <label key={v} className={cx("u-seg-opt", value === v && "on")}>
          <input type="radio" name={name} value={v} checked={value === v} onChange={() => onChange(v)} />
          <span>{t}</span>
        </label>
      ))}
    </div>
  );
}

export type Person = { id: string | number; name: string; email?: string; [k: string]: unknown };

/** Type a name, choose from what the endpoint finds (it answers {key: [...]}). */
export function PersonSearch({ endpoint, listKey = "students", value, onChange, placeholder = "Type a student's name", none, label = "Student", autoFocus, freeText }: {
  endpoint: string; listKey?: string; value: Person | null; onChange: (p: Person | null) => void; placeholder?: string; none?: string; label?: string; autoFocus?: boolean;
  /** Also offer what was typed, for someone not in Canvas yet: the words for that choice. */
  freeText?: (typed: string) => string;
}) {
  const [q, setQ] = useState("");
  const [found, setFound] = useState<Person[] | null>(null);
  const [error, setError] = useState("");
  const [active, setActive] = useState(0);
  const seq = useRef(0);
  const input = useRef<HTMLInputElement>(null);
  const list = useId();
  useEffect(() => {
    const term = q.trim();
    if (term.length < 2) { setFound(null); return; }
    const mine = ++seq.current;
    const t = setTimeout(async () => {
      try {
        const out = await api<any>(`${endpoint}${endpoint.includes("?") ? "&" : "?"}q=${encodeURIComponent(term)}`);
        const list: Person[] = out[listKey] || [];
        if (freeText && term.length > 3) list.push({ id: 0, name: term, free: true });
        if (mine === seq.current) { setFound(list); setError(""); setActive(0); }
      } catch (e) { if (mine === seq.current) setError((e as Error).message); }
    }, 220);
    return () => clearTimeout(t);
  }, [q, endpoint, listKey]); // eslint-disable-line react-hooks/exhaustive-deps
  if (value) {
    return (
      <div className="u-row u-person-chosen">
        <strong>{value.name}</strong>{value.email ? <span className="u-muted u-small">{value.email}</span> : null}
        <Button variant="quiet" size="small" onClick={() => { onChange(null); setQ(""); setTimeout(() => input.current?.focus()); }}>Change</Button>
      </div>
    );
  }
  const choose = (p: Person) => { onChange(p); setFound(null); setQ(""); };
  return (
    <div className="u-person">
      <input ref={input} className="u-input" type="search" autoComplete="off" placeholder={placeholder} aria-label={label} value={q} autoFocus={autoFocus}
        role="combobox" aria-expanded={!!found?.length} aria-controls={list} aria-autocomplete="list"
        aria-activedescendant={found?.length ? `${list}-${active}` : undefined}
        onChange={(e) => setQ(e.target.value)}
        onKeyDown={(e) => {
          if (!found?.length) return;
          if (e.key === "ArrowDown") { e.preventDefault(); setActive((active + 1) % found.length); }
          else if (e.key === "ArrowUp") { e.preventDefault(); setActive((active - 1 + found.length) % found.length); }
          else if (e.key === "Enter") { e.preventDefault(); choose(found[active]); }
          else if (e.key === "Escape") setFound(null);
        }} />
      {error ? <p className="u-small u-error">{error}</p> : null}
      {found ? (
        <ul className="u-person-list" id={list} role="listbox" aria-label={`Matching ${label.toLowerCase()}s`}>
          {found.length ? found.map((p, i) => (
            <li key={p.id} id={`${list}-${i}`} role="option" aria-selected={i === active} className={cx(i === active && "on")}
              onMouseDown={(e) => { e.preventDefault(); choose(p); }} onMouseEnter={() => setActive(i)}>
              {p.free && freeText ? <span className="u-muted">{freeText(p.name)}</span> : <><strong>{p.name}</strong>{p.email ? <span className="u-muted u-small"> {p.email}</span> : null}</>}
            </li>
          )) : <li className="u-muted u-small none">{none || "Nobody found."}</li>}
        </ul>
      ) : null}
    </div>
  );
}
