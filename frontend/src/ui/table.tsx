// A table that sorts by any column, finds as you type (highlighting what
// matched), remembers both for the tab, and opens a row beside the list:
// click a row, or move with ↑ ↓ (or j k) and press Enter.
//
// Its find and sort are in the address too, so a copied link opens the same
// view. When the page brings new data while the pointer is over the table,
// rows don't move under it: a pill offers the updates instead, and rows that
// changed glow briefly when they arrive. Pointing at a row can load what
// opening it needs (`prefetch`), and opening a row carries its name across
// to the side panel's title where the browser can animate that.

import { Children, Fragment, createContext, isValidElement, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { useSearchParams } from "react-router";
import { SearchBox, cx, plural } from "./basics";
import { useStored } from "../lib/state";
import { setTurn, useMedia } from "./panel";

// When someone last clicked or typed: data that changes right after that is their own doing, not news.
let lastTouch = 0;
if (typeof window !== "undefined") ["pointerdown", "keydown", "input", "change"].forEach((t) => window.addEventListener(t, () => { lastTouch = Date.now(); }, true));

const reduced = () => typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Run a change that opens or moves a side panel, carrying `from`'s look into the panel's title. */
export function withSubjectMotion(from: HTMLElement | null, change: () => void) {
  const doc = document as Document & { startViewTransition?: (cb: () => void) => { finished: Promise<void> } };
  if (!from || !doc.startViewTransition || reduced()) { change(); return; }
  from.style.setProperty("view-transition-name", "u-subject");
  const t = doc.startViewTransition(() => {
    from.style.removeProperty("view-transition-name");
    document.documentElement.classList.add("u-vt");
    flushSync(change);
  });
  t.finished.finally(() => document.documentElement.classList.remove("u-vt"));
}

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
  /** Leave out on phones (a column that repeats what the rows already say). */
  phone?: false;
};

const labelText = (l: ReactNode) => (typeof l === "string" || typeof l === "number" ? String(l) : "");

/** A number cell: a zero is a quiet dash (read as 0), so the real counts stand out. */
function numCell(v: ReactNode): ReactNode {
  return v === 0 || v === "0" ? <span className="u-zero"><span aria-hidden="true">–</span><span className="u-hide">0</span></span> : v;
}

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

export function DataTable<R>({ id, rows: incoming, columns: given, rowKey, findText, findLabel = "Find", tools, selected, onOpen, rowClass, empty, noun = ["row", "rows"], limit = 400, caption, prefetch, pick, group }: {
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
  /** Load what opening this row needs, when the pointer rests on it. */
  prefetch?: (r: R) => void;
  /** A tick box on each row, and one in the header that ticks or unticks every row shown (it follows Find). */
  pick?: { has: (r: R) => boolean; set: (rows: R[], on: boolean) => void; label: (r: R) => string; disabled?: (r: R) => boolean };
  /** Rows in groups, each under a tinted band naming it, in this order; sorting works inside each group. */
  group?: { of: (r: R) => string; order: string[] };
}) {
  const columns: Column<R>[] = pick ? [{ key: "__pick", label: "", srLabel: "Tick", className: "u-pick",
    render: (r) => <input type="checkbox" aria-label={pick.label(r)} checked={pick.has(r)} disabled={pick.disabled?.(r)}
      onClick={(e) => e.stopPropagation()} onChange={(e) => pick.set([r], e.target.checked)} /> }, ...given] : given;
  // Wider tables become stacked rows on phones; a table of a few counts sizes to fit.
  const stack = columns.length >= 4 || (columns.length === 3 && !columns.every((c) => c.rowHeader || c.num));
  const fit = columns.length <= 4 && columns.every((c) => c.rowHeader || c.num);
  const phoneCounts = columns.every((c) => c.rowHeader || c.num || c.phone === false);
  const [params, setParams] = useSearchParams();
  const [storedQ, setStoredQ] = useStored(`table:${id}:q`, "");
  const [storedSort, setStoredSort] = useStored<{ key: string; dir: 1 | -1 } | null>(`table:${id}:sort`, null);
  // The address wins over what the tab remembered, so a link opens the view it was copied from.
  const urlSort = params.get(`${id}.sort`);
  const q = params.has(`${id}.q`) ? params.get(`${id}.q`) || "" : storedQ;
  const sort: { key: string; dir: 1 | -1 } | null = urlSort ? { key: urlSort.replace(/^-/, ""), dir: urlSort.startsWith("-") ? -1 : 1 } : params.has(`${id}.sort`) ? null : storedSort;
  const toUrl = (name: string, v: string | null) => setParams((p) => { const n = new URLSearchParams(p); if (v) n.set(`${id}.${name}`, v); else n.delete(`${id}.${name}`); return n; }, { replace: true });
  const setQ = (v: string) => { setStoredQ(v); toUrl("q", v); };
  const setSort = (v: { key: string; dir: 1 | -1 } | null) => { setStoredSort(v); toUrl("sort", v ? `${v.dir === -1 ? "-" : ""}${v.key}` : null); };

  // Updates that arrive while the pointer is over the table wait for a pill.
  const over = useRef(false);
  const [rows, setRows] = useState(incoming);
  const [waiting, setWaiting] = useState<R[] | null>(null);
  const [glow, setGlow] = useState<Set<string>>(new Set());
  const sigs = useRef(new Map<string, string>());
  const sigOf = (r: R) => { try { return JSON.stringify(r); } catch { return ""; } };
  const changedIn = (next: R[]) => {
    const out = new Set<string>();
    for (const r of next) { const k = rowKey(r), s = sigOf(r); if (sigs.current.size && sigs.current.get(k) !== s) out.add(k); }
    return out;
  };
  const take = (next: R[]) => {
    const ch = changedIn(next);
    sigs.current = new Map(next.map((r) => [rowKey(r), sigOf(r)]));
    setRows(next); setWaiting(null);
    if (ch.size && ch.size < next.length) { setGlow(ch); setTimeout(() => setGlow(new Set()), 1800); }
  };
  // Compare by content: pages often build a new array each time they draw.
  const incomingSig = incoming.map((r) => `${rowKey(r)}\u0001${sigOf(r)}`).join("\u0002");
  const shownSig = useRef(incomingSig);
  useEffect(() => {
    if (incomingSig === shownSig.current) { if (incoming !== rows) setRows(incoming); return; }
    shownSig.current = incomingSig;
    const theirs = Date.now() - lastTouch < 1500;
    if (over.current && !theirs && rows.length) setWaiting(incoming);
    else take(incoming);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [incomingSig]);
  if (!sigs.current.size && rows.length) sigs.current = new Map(rows.map((r) => [rowKey(r), sigOf(r)]));
  const prefetchTimer = useRef(0);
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
    if (group) {
      const at = (r: R) => { const i = group.order.indexOf(group.of(r)); return i < 0 ? group.order.length : i; };
      out = out.map((r, i) => [r, i] as const).sort((a, b) => at(a[0]) - at(b[0]) || a[1] - b[1]).map(([r]) => r);
    }
    return out;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, q, sort, columns, findText, group?.order.join("\u0001")]);
  const groupCount = useMemo(() => {
    const n = new Map<string, number>();
    if (group) filtered.forEach((r) => n.set(group.of(r), (n.get(group.of(r)) || 0) + 1));
    return n;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filtered]);

  useEffect(() => setShown(limit), [q, limit]);

  const keys = filtered.slice(0, shown).map(rowKey);
  const move = (d: number) => {
    const cur = focus ?? selected ?? null;
    const i = cur ? keys.indexOf(cur) : -1;
    const n = keys[Math.max(0, Math.min(keys.length - 1, i + d))];
    if (!n) return;
    setFocus(n);
    setTurn(d > 0 ? "next" : "prev");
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

  // On a phone, three or more filters (with the sort) fold into one Filters button, so the first rows
  // show without scrolling past a stack of boxes. The search box stays out, since it's used most.
  const phone = useMedia("(max-width: 600px)");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const toolList = Children.toArray(isValidElement<{ children?: ReactNode }>(tools) && tools.type === Fragment ? tools.props.children : tools);
  const phoneSort = stack && columns.some((c) => c.sort);
  const fold = phone && toolList.length + (phoneSort ? 1 : 0) >= 3;
  const sortBox = phoneSort ? (
    <label className="u-phone-sort">
      <span className="u-hide">Sort by</span>
      <select value={sort ? `${sort.dir === -1 ? "-" : ""}${sort.key}` : ""} onChange={(e) => { const v = e.target.value; setSort(v ? { key: v.replace(/^-/, ""), dir: v.startsWith("-") ? -1 : 1 } : null); }}>
        <option value="">Sort: as listed</option>
        {columns.filter((c) => c.sort && labelText(c.label)).flatMap((c) => [
          <option key={c.key} value={c.key}>{`Sort: ${labelText(c.label)}${c.num ? ", low first" : ""}`}</option>,
          <option key={`-${c.key}`} value={`-${c.key}`}>{`Sort: ${labelText(c.label)}${c.num ? ", high first" : ", Z to A"}`}</option>,
        ])}
      </select>
    </label>
  ) : null;

  return (
    <FindCtx.Provider value={q}>
      {(findText || tools) ? (
        <div className="u-table-tools">
          {findText ? <SearchBox value={q} onChange={setQ} label={findLabel} onKeyDown={onKey} /> : null}
          {fold ? (
            <details className="u-filters" open={filtersOpen} onToggle={(e) => setFiltersOpen((e.currentTarget as HTMLDetailsElement).open)}>
              <summary className="u-filters-button">Filters and sort</summary>
              <div className="u-filters-body">{tools}{sortBox}</div>
            </details>
          ) : <>{tools}{sortBox}</>}
          {waiting ? <button type="button" className="u-updates" onClick={() => take(waiting)}>Updates: show them</button> : null}
          <span className="u-table-count">{filtered.length === rows.length ? plural(rows.length, noun[0], noun[1]) : `${filtered.length} of ${plural(rows.length, noun[0], noun[1])}`}</span>
        </div>
      ) : null}
      {filtered.length ? (
        <div className="u-table-wrap" onPointerEnter={() => { over.current = true; }} onPointerLeave={() => { over.current = false; if (waiting) take(waiting); }}>
          {waiting && !(findText || tools) ? <button type="button" className="u-updates floating" onClick={() => take(waiting)}>Updates: show them</button> : null}
          <table className={cx("u-table", stack && "u-stack-phone", fit && "u-table-fit", phoneCounts && "u-phone-counts")} tabIndex={onOpen ? 0 : undefined} onKeyDown={onKey} aria-label={caption}>
            <thead>
              <tr>
                {columns.map((c) => {
                  const on = sort?.key === c.key;
                  return (
                    <th key={c.key} scope="col" className={cx(c.num && "num", c.phone === false && "u-no-phone", c.className)} aria-sort={on ? (sort!.dir === 1 ? "ascending" : "descending") : undefined}>
                      {c.key === "__pick" && pick ? <PickAll rows={filtered.filter((r) => !pick.disabled?.(r))} has={pick.has} set={pick.set} noun={noun} /> : c.sort ? (
                        // A column whose label is hidden keeps it inside its sort button, so the button has a name.
                        <button type="button" onClick={() => setSort(on ? (sort!.dir === 1 ? { key: c.key, dir: -1 } : null) : { key: c.key, dir: 1 })}>
                          {c.label}{c.srLabel ? <span className="u-hide">{c.srLabel}</span> : null}<span aria-hidden="true">{on ? (sort!.dir === 1 ? "↑" : "↓") : ""}</span>
                        </button>
                      ) : c.label}
                      {c.srLabel && !(c.sort && c.key !== "__pick") ? <span className="u-hide">{c.srLabel}</span> : null}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody ref={body}>
              {filtered.slice(0, shown).map((r, i, list) => {
                const k = rowKey(r);
                const g = group ? group.of(r) : "";
                const band = group && (i === 0 || group.of(list[i - 1]) !== g)
                  ? <tr key={`g:${g}`} className="u-group"><th scope="colgroup" colSpan={columns.length}>{g}<span className="u-group-n">{groupCount.get(g)}</span></th></tr> : null;
                return (<Fragment key={k}>{band}
                  <tr key={k} data-key={k} className={cx(onOpen && "clickable", focus === k && "u-row-focus", glow.has(k) && "u-row-changed", rowClass?.(r))} aria-selected={onOpen ? selected === k : undefined}
                    onPointerEnter={prefetch ? () => { clearTimeout(prefetchTimer.current); prefetchTimer.current = window.setTimeout(() => prefetch(r), 120); } : undefined}
                    onPointerLeave={prefetch ? () => clearTimeout(prefetchTimer.current) : undefined}
                    onClick={onOpen ? (e) => {
                      if ((e.target as HTMLElement).closest("a,button,input,select,label")) return;
                      setFocus(k);
                      const head = (e.currentTarget as HTMLElement).querySelector<HTMLElement>("th[scope=row]");
                      if (selected) onOpen(r); else withSubjectMotion(head, () => onOpen(r));
                    } : undefined}>
                    {columns.map((c) => c.rowHeader
                      ? <th key={c.key} scope="row" className={cx(c.num && "num", c.phone === false && "u-no-phone", c.className)}>{c.render(r)}</th>
                      : <td key={c.key} data-label={labelText(c.label) || c.srLabel || ""} className={cx(c.num && "num", c.phone === false && "u-no-phone", c.className)}>{c.num ? numCell(c.render(r)) : c.render(r)}</td>)}
                  </tr></Fragment>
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

/** The header tick box: ticks every row shown, or unticks them; mixed when some are ticked. */
function PickAll<R>({ rows, has, set, noun }: { rows: R[]; has: (r: R) => boolean; set: (rows: R[], on: boolean) => void; noun: [string, string] }) {
  const n = rows.filter(has).length;
  const all = rows.length > 0 && n === rows.length;
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => { if (ref.current) ref.current.indeterminate = n > 0 && !all; }, [n, all]);
  return <input ref={ref} type="checkbox" disabled={!rows.length} checked={all} onChange={() => set(rows, !all)}
    aria-label={all ? `Untick all ${rows.length} ${rows.length === 1 ? noun[0] : noun[1]} shown` : `Tick all ${rows.length} ${rows.length === 1 ? noun[0] : noun[1]} shown`}
    title={all ? "Untick all shown" : "Tick all shown"} />;
}
