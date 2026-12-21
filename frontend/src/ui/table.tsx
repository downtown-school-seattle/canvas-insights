// A table that sorts by any column, finds as you type (highlighting what
// matched), remembers both for the tab, and opens a row beside the list:
// click a row, or move with ↑ ↓ (or j k) and press Enter.

import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { SearchBox, cx, plural } from "./basics";
import { useStored } from "../lib/state";

export type Column<R> = {
  key: string;
  label: ReactNode;
  /** Shown to screen readers when the header is blank. */
  srLabel?: string;
  num?: boolean;
  /** What the column sorts by; leave out for a column that doesn't sort. */
  sort?: (r: R) => string | number;
  render: (r: R) => ReactNode;
  /** Row header (the thing each row is about). */
  rowHeader?: boolean;
  className?: string;
};

const FindCtx = createContext("");
/** Text with the current find words highlighted. */
export function Hl({ children }: { children: string | number | null | undefined }) {
  const q = useContext(FindCtx).trim();
  const text = children === null || children === undefined ? "" : String(children);
  if (!q) return <>{text}</>;
  const lower = text.toLowerCase();
  const at = lower.indexOf(q.toLowerCase());
  if (at < 0) return <>{text}</>;
  return <>{text.slice(0, at)}<mark>{text.slice(at, at + q.length)}</mark>{text.slice(at + q.length)}</>;
}

export function DataTable<R>({ id, rows, columns, rowKey, findText, findLabel = "Find", tools, selected, onOpen, rowClass, empty, noun = ["row", "rows"], limit = 400, caption }: {
  /** Names the table for remembering its sort and find for the tab. */
  id: string;
  rows: R[];
  columns: Column<R>[];
  rowKey: (r: R) => string;
  findText?: (r: R) => string;
  findLabel?: string;
  tools?: ReactNode;
  selected?: string | null;
  onOpen?: (r: R) => void;
  rowClass?: (r: R) => string | undefined;
  empty?: ReactNode;
  noun?: [string, string];
  limit?: number;
  caption?: string;
}) {
  const [q, setQ] = useStored(`table:${id}:q`, "");
  const [sort, setSort] = useStored<{ key: string; dir: 1 | -1 } | null>(`table:${id}:sort`, null);
  const [shown, setShown] = useState(limit);
  const [focus, setFocus] = useState<string | null>(null);
  const body = useRef<HTMLTableSectionElement>(null);

  const filtered = useMemo(() => {
    const t = q.trim().toLowerCase();
    let out = t && findText ? rows.filter((r) => findText(r).toLowerCase().includes(t)) : rows.slice();
    const col = sort && columns.find((c) => c.key === sort.key);
    if (col?.sort) {
      const f = col.sort;
      out = out.slice().sort((a, b) => {
        const x = f(a), y = f(b);
        return (typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), undefined, { numeric: true })) * sort!.dir;
      });
    }
    return out;
  }, [rows, q, sort, columns, findText]);

  useEffect(() => setShown(limit), [q, limit]);

  const keys = filtered.slice(0, shown).map(rowKey);
  const move = (d: number) => {
    const cur = focus ?? selected ?? null;
    const i = cur ? keys.indexOf(cur) : -1;
    const n = keys[Math.max(0, Math.min(keys.length - 1, i + d))];
    if (!n) return;
    setFocus(n);
    [...(body.current?.querySelectorAll<HTMLElement>("tr[data-key]") || [])].find((r) => r.dataset.key === n)?.scrollIntoView?.({ block: "nearest" });
    if (onOpen && selected) {
      const r = filtered.find((x) => rowKey(x) === n);
      if (r) onOpen(r);
    }
  };
  const onKey = (e: React.KeyboardEvent) => {
    if (!onOpen) return;
    const tag = (e.target as HTMLElement).tagName;
    if (tag === "INPUT" && e.key !== "ArrowDown") return;
    if (e.key === "ArrowDown" || e.key === "j") { e.preventDefault(); move(1); if (tag === "INPUT") (body.current?.closest("table") as HTMLElement | null)?.focus(); }
    else if (e.key === "ArrowUp" || e.key === "k") { e.preventDefault(); move(-1); }
    else if (e.key === "Enter" && focus) {
      const r = filtered.find((x) => rowKey(x) === focus);
      if (r) { e.preventDefault(); onOpen(r); }
    }
  };

  return (
    <FindCtx.Provider value={q}>
      {(findText || tools) ? (
        <div className="u-table-tools">
          {findText ? <SearchBox value={q} onChange={setQ} label={findLabel} onKeyDown={onKey} /> : null}
          {tools}
          <span className="u-table-count">{filtered.length === rows.length ? plural(rows.length, noun[0], noun[1]) : `${filtered.length} of ${plural(rows.length, noun[0], noun[1])}`}</span>
        </div>
      ) : null}
      {filtered.length ? (
        <div className="u-table-wrap">
          <table className="u-table" tabIndex={onOpen ? 0 : undefined} onKeyDown={onKey} aria-label={caption}>
            <thead>
              <tr>
                {columns.map((c) => {
                  const on = sort?.key === c.key;
                  return (
                    <th key={c.key} scope="col" className={cx(c.num && "num", c.className)} aria-sort={on ? (sort!.dir === 1 ? "ascending" : "descending") : undefined}>
                      {c.sort ? (
                        <button type="button" onClick={() => setSort(on ? (sort!.dir === 1 ? { key: c.key, dir: -1 } : null) : { key: c.key, dir: 1 })}>
                          {c.label}<span aria-hidden="true">{on ? (sort!.dir === 1 ? "↑" : "↓") : ""}</span>
                        </button>
                      ) : c.label}
                      {c.srLabel ? <span className="u-hide">{c.srLabel}</span> : null}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody ref={body}>
              {filtered.slice(0, shown).map((r) => {
                const k = rowKey(r);
                return (
                  <tr key={k} data-key={k} className={cx(onOpen && "clickable", focus === k && "u-row-focus", rowClass?.(r))} aria-selected={onOpen ? selected === k : undefined}
                    onClick={onOpen ? (e) => { if ((e.target as HTMLElement).closest("a,button,input,select,label")) return; setFocus(k); onOpen(r); } : undefined}>
                    {columns.map((c) => c.rowHeader
                      ? <th key={c.key} scope="row" className={cx(c.num && "num", c.className)}>{c.render(r)}</th>
                      : <td key={c.key} className={cx(c.num && "num", c.className)}>{c.render(r)}</td>)}
                  </tr>
                );
              })}
            </tbody>
          </table>
          {filtered.length > shown ? (
            <div className="u-row" style={{ padding: 12, justifyContent: "center" }}>
              <button type="button" className="u-btn quiet" onClick={() => setShown(shown + limit)}>Show {Math.min(limit, filtered.length - shown)} more</button>
            </div>
          ) : null}
        </div>
      ) : (
        <div className="u-empty">{rows.length ? "Nothing matches." : empty || "Nothing here yet."}</div>
      )}
    </FindCtx.Provider>
  );
}
