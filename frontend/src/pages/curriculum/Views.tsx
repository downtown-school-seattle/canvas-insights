// Scope & sequence's views across courses: vertical alignment, across
// departments, the timeline of summatives, and connections.

import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { plural, Help } from "../../ui/basics";
import {
  CLink, TYPE_ORDER, byKey, checksOf, courseHref, fullDate, groupsFor, itemById, kinds, safeUrl, shortDate, useCur,
} from "./shared";

const enc = encodeURIComponent;
const go = (nav: (to: string) => void, ...parts: string[]) => nav(`/curriculum/${parts.map(enc).join("/")}`);

function Pick({ id, label, value, onChange, children }: { id: string; label: string; value: string; onChange: (v: string) => void; children: React.ReactNode }) {
  return <label className="inline-pick" htmlFor={id}>{label} <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>{children}</select></label>;
}

// --- Vertical alignment ---------------------------------------------------------------

export function Align({ arg }: { arg: string }) {
  const { data } = useCur();
  const nav = useNavigate();
  if (!data.departments.length) return <p className="u-muted">No courses here yet.</p>;
  const [a, b] = arg.split("/");
  const dept = data.departments.includes(a) ? a : data.departments[0];
  const kind = kinds(data).find((k) => k.id === b) || kinds(data)[0];
  if (!kind) return <p className="u-muted">There are no shared lists yet.</p>;
  const courses = data.courses.filter((c: any) => c.department === dept);
  const used = new Set<string>(courses.flatMap((c: any) => c.page.units.flatMap((u: any) => checksOf(u, kind.id).map((x) => x.id))));
  const groups = groupsFor(data, kind, dept, used);
  const hidden = courses.filter((c: any) => c.page.private).length;
  const noun = kind.name.toLowerCase();
  const canvas = courses.filter((c: any) => c.source !== "manual");
  const keys = new Set(courses.map((c: any) => c.key));
  const repeats = (data.repeats || []).filter((r: any) => r.keys.some((k: string) => keys.has(k)))
    .map((r: any) => `“${r.title}” is a summative in ${r.keys.map((k: string) => byKey(data, k)?.name || k).join(" and ")}.`);
  return (
    <>
      <div className="view-head">
        <Pick id="dept" label="Department" value={dept} onChange={(v) => go(nav, "align", v, kind.id)}>{data.departments.map((d: string) => <option key={d} value={d}>{d}</option>)}</Pick>
        <Pick id="kind" label="List" value={kind.id} onChange={(v) => go(nav, "align", dept, v)}>{kinds(data).map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}</Pick>
      </div>
      <p className="lede">Where each of the {noun} shows up across {dept}. A cell fills in when a teacher checks it on a unit.</p>
      {hidden ? <p className="note-bar">{plural(hidden, "course page")} in {dept} {hidden === 1 ? "is" : "are"} still a draft, so {hidden === 1 ? "it isn't" : "they aren't"} shown here until {hidden === 1 ? "it's" : "they're"} marked ready.</p> : null}
      {!groups.some((g) => g.items.length) ? (
        <div className="sheet pad empty-state">
          <p>There's nothing on the {noun} list{kind.per_department ? ` for ${dept} or the whole school` : ""} yet. Once curriculum leads add to it, and teachers check items on their units, this grid shows where each one is taught.</p>
          {data.me.lead ? <p><Link to={`/curriculum/lists/${enc(kind.id)}`}>Add to the list</Link></p> : null}
        </div>
      ) : (
        <div className="table-wrap sheet"><table className="align">
          <thead><tr><th scope="col">{kind.name}</th>{courses.map((c: any) => <th key={c.key} scope="col"><span className="muted">{c.code}</span><Link to={courseHref(c.key)}>{c.name}</Link></th>)}</tr></thead>
          <tbody>{groups.filter((g) => g.items.length).flatMap((g) => [
            <tr key={`g:${g.label}`} className="group"><th scope="colgroup" colSpan={courses.length + 1}>{g.label}</th></tr>,
            ...g.items.map((s: any) => {
              const cells = courses.map((c: any) => c.page.units.map((u: any) => ({ u, s: checksOf(u, kind.id).find((x) => x.id === s.id) })).filter((h: any) => h.s));
              const n = cells.filter((h: any[]) => h.length).length;
              return (
                <tr key={s.id}>
                  <th scope="row">{s.name}{s.retired ? " (retired)" : ""}<span className="muted block">{n ? `In ${n} of ${courses.length}` : "Not checked in any course"}</span></th>
                  {cells.map((hits: any[], j: number) => <td key={courses[j].key} className={hits.length ? "hit" : "miss"}>{hits.length ? hits.map((h, k) => (
                    <div key={k} className="hit-item"><span className="hit-unit">✓ {h.u.title || "Untitled unit"}</span>{h.s.note ? <span className="hit-note">{h.s.note}</span> : null}</div>
                  )) : <span className="visually-hidden">Not checked</span>}</td>)}
                </tr>
              );
            }),
          ])}</tbody>
        </table></div>
      )}
      {canvas.length ? (
        <section className="sheet">
          <h2 className="sheet-h">How {dept} assesses, from Canvas</h2>
          <p className="pad u-muted">Counts of this year's summatives by type. Useful for spotting gaps before units are checked against the lists.</p>
          {repeats.length ? <ul className="findings">{repeats.map((n: string) => <li key={n}>{n}</li>)}</ul> : null}
          <div className="table-wrap"><table className="mix">
            <thead><tr><th scope="col">Course</th>{TYPE_ORDER.map((k) => <th key={k} scope="col" className="num">{data.types[k]}</th>)}<th scope="col" className="num">Total</th></tr></thead>
            <tbody>{canvas.map((c: any) => {
              const counts: Record<string, number> = {};
              for (const s of c.summatives) counts[s.type] = (counts[s.type] || 0) + 1;
              return <tr key={c.key}><th scope="row"><Link to={courseHref(c.key)}>{c.name}</Link></th>
                {TYPE_ORDER.map((k) => <td key={k} className={counts[k] ? "num" : "num zero"}>{counts[k] || "–"}</td>)}<td className="num">{c.summatives.length}</td></tr>;
            })}</tbody>
          </table></div>
        </section>
      ) : null}
    </>
  );
}

// --- Across departments: where one list item shows up school-wide -------------------

export function Across({ arg }: { arg: string }) {
  const { data } = useCur();
  const nav = useNavigate();
  const [a, b] = arg.split("/");
  const kind = kinds(data).find((k) => k.id === a) || kinds(data).find((k) => !k.per_department) || kinds(data)[0];
  if (!kind) return <p className="u-muted">There are no shared lists yet.</p>;
  const chips = <div className="chips">{kinds(data).map((k) => <Link key={k.id} className="chip" to={`/curriculum/across/${enc(k.id)}`} aria-current={k.id === kind.id ? "true" : undefined}>{k.name}</Link>)}</div>;
  const lede = <p className="lede">Where one item shows up in everything we teach, across departments. Teachers check it on a unit and say how it shows up.</p>;
  const items = (data.lists.items || []).filter((i: any) => i.kind === kind.id && !i.retired);
  if (!items.length) return <>{lede}{chips}<div className="sheet pad empty-state">
    <p>The {kind.name.toLowerCase()} list is empty. Once curriculum leads add to it and teachers check items on their units, this page gathers where each one shows up.</p>
    {data.me.lead ? <p><Link to={`/curriculum/lists/${enc(kind.id)}`}>Add to the list</Link></p> : null}
  </div></>;
  const item = items.find((i: any) => i.id === b) || items[0];
  const byDept = data.departments.map((dept: string) => {
    const rows: any[] = [];
    for (const c of data.courses.filter((x: any) => x.department === dept)) for (const u of c.page.units) {
      const hit = checksOf(u, kind.id).find((x) => x.id === item.id);
      if (hit) rows.push({ c, u, note: hit.note });
    }
    return { dept, rows };
  });
  const total = byDept.reduce((n: number, d: any) => n + d.rows.length, 0);
  const drafts = data.courses.filter((c: any) => c.page.private).length;
  return (
    <>
      {lede}{chips}
      <Pick id="item" label={kind.name.replace(/s$/, "")} value={item.id} onChange={(v) => go(nav, "across", kind.id, v)}>
        {items.map((i: any) => <option key={i.id} value={i.id}>{i.name}{i.department ? ` (${i.department})` : ""}</option>)}
      </Pick>
      <div className="split">
        <section className="sheet">
          <div className="pad"><h2 className="theme-title">{item.name}</h2>{item.description ? <p className="u-muted">{item.description}</p> : null}</div>
          {byDept.filter((d: any) => d.rows.length).map((d: any) => <div key={d.dept} className="theme-dept"><h3>{d.dept}</h3>
            <ul className="plain">{d.rows.map((r: any, i: number) => <li key={i}><span><Link to={courseHref(r.c.key)}>{r.c.name}</Link>, {r.u.title || "untitled unit"}</span>
              {r.note ? <span className="block">{r.note}</span> : <span className="block muted">No sentence yet</span>}</li>)}</ul></div>)}
          {total ? null : <p className="pad u-muted">No units check this yet.</p>}
        </section>
        <section className="sheet pad">
          <h3 className="sheet-h">Units by department</h3>
          <dl className="counts">{byDept.flatMap((d: any) => [<dt key={`t${d.dept}`}>{d.dept}</dt>, <dd key={`d${d.dept}`} className={d.rows.length ? "" : "muted"}>{d.rows.length || "None yet"}</dd>])}</dl>
          <p className="fine">A gap is a question for the department, not a judgment.</p>
          {drafts ? <p className="fine">{plural(drafts, "draft page")} from other departments {drafts === 1 ? "isn't" : "aren't"} counted until marked ready.</p> : null}
        </section>
      </div>
    </>
  );
}

// --- Charts: shared pieces ------------------------------------------------------------

const clip = (t: string, n: number) => { t = t || ""; return t.length > n ? `${t.slice(0, n - 1).trimEnd()}…` : t; };
function useWidth<T extends HTMLElement>(fallback: number) {
  const ref = useRef<T>(null);
  const [w, setW] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const read = () => setW(Math.round(el.clientWidth || fallback));
    read();
    const ro = new ResizeObserver(read);
    ro.observe(el);
    return () => ro.disconnect();
  }, [fallback]);
  return [ref, w || fallback] as const;
}
type Tip = { x: number; y: number; lines: string[] } | null;
/** One tooltip for a chart: follows the pointer, or the focused mark. */
function useTip(wrap: React.RefObject<HTMLElement | null>) {
  const [tip, setTip] = useState<Tip>(null);
  const show = (target: Element, lines: string[]) => {
    const w = wrap.current;
    if (!w) return;
    const box = w.getBoundingClientRect(), r = target.getBoundingClientRect();
    let left = r.left - box.left + w.scrollLeft + r.width / 2 + 12;
    if (left + 260 > w.scrollLeft + box.width) left = r.left - box.left + w.scrollLeft - 262;
    setTip({ x: Math.max(4, left), y: Math.max(4, r.top - box.top + r.height / 2 - 18), lines });
  };
  const node = tip ? <div className="viz-tip" role="tooltip" style={{ left: tip.x, top: tip.y }}>{tip.lines.map((l, i) => i ? <span key={i} className="block">{l}</span> : <strong key={i} className="block">{l}</strong>)}</div> : null;
  const on = (lines: string[]) => ({
    onMouseEnter: (e: React.SyntheticEvent) => show(e.currentTarget, lines), onFocus: (e: React.SyntheticEvent) => show(e.currentTarget, lines),
    onMouseLeave: () => setTip(null), onBlur: () => setTip(null),
  });
  return { node, on, hide: () => setTip(null) };
}

// --- Timeline: every summative on its due date, and units where they fall --------------

function gradesOf(g: string) {
  const out = new Set<number>();
  for (const part of String(g || "").split(/[,;/ ]+/)) {
    const m = part.match(/^(\d{1,2})\s*[-\u2013\u2014]\s*(\d{1,2})$/);
    if (m) { for (let x = +m[1]; x <= +m[2] && x - +m[1] < 13; x++) out.add(x); }
    else if (/^\d{1,2}$/.test(part)) out.add(+part);
  }
  return [...out];
}
const DAY = 86400000;
const weekOf = (t: number) => { const d = new Date(t); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return d.getTime(); };
const iso = (t: number) => new Date(t).toISOString();

export function Timeline({ arg }: { arg: string }) {
  const { data } = useCur();
  const nav = useNavigate();
  const [a, b, c3] = arg.split("/");
  const by = ["grade", "course", "department"].includes(a) ? a : "grade";
  const dept = data.departments.includes(b) ? b : "";
  const shown = new Set((c3 || "").split(",").filter((t) => data.types[t]));
  const typeOn = (t: string) => !shown.size || shown.has(t);
  const to = (bb: string, dd: string, ts: Set<string>) => nav(`/curriculum/timeline/${bb}/${enc(dd)}/${[...ts].join(",")}`);
  const [wrapRef, wrapW] = useWidth<HTMLDivElement>(900);
  const tip = useTip(wrapRef);
  const scrolled = useRef("");

  const courses = data.courses.filter((c: any) => !dept || c.department === dept);
  const items: { c: any; s: any; t: number }[] = [];
  for (const c of courses) for (const s of c.summatives) if (s.due_at && typeOn(s.type)) items.push({ c, s, t: new Date(s.due_at).getTime() });
  items.sort((x, y) => x.t - y.t);
  const undated = courses.reduce((n: number, c: any) => n + c.summatives.filter((s: any) => !s.due_at && typeOn(s.type)).length, 0);

  let lanes: any[] = [];
  if (by === "grade") {
    const m = new Map<number | "none", any[]>();
    for (const c of courses) for (const g of (gradesOf(c.grades).length ? gradesOf(c.grades) : ["none" as const])) { if (!m.has(g)) m.set(g, []); m.get(g)!.push(c); }
    const keys = [...m.keys()].sort((x, y) => (x === "none" ? 1 : 0) - (y === "none" ? 1 : 0) || (x as number) - (y as number));
    lanes = keys.map((g) => ({ label: g === "none" ? "No grade" : `Grade ${g}`, courses: new Set(m.get(g)), muted: g === "none" }));
  } else if (by === "department") {
    lanes = data.departments.filter((d: string) => !dept || d === dept).map((d: string) => ({ label: d, courses: new Set(courses.filter((c: any) => c.department === d)) }));
  } else {
    for (const d of data.departments.filter((x: string) => !dept || x === dept)) {
      const dc = courses.filter((c: any) => c.department === d);
      if (!dc.length) continue;
      lanes.push({ header: d });
      for (const c of dc) lanes.push({ label: c.name, sub: c.code, courses: new Set([c]), course: c });
    }
  }
  lanes = lanes.filter((l) => l.header || l.courses.size);

  const controls = (
    <div className="view-head viz-filters">
      <Pick id="tlBy" label="Rows by" value={by} onChange={(v) => to(v, dept, shown)}>{[["grade", "Grade"], ["course", "Course"], ["department", "Department"]].map(([v, t]) => <option key={v} value={v}>{t}</option>)}</Pick>
      <Pick id="tlDept" label="Show" value={dept} onChange={(v) => to(by, v, shown)}><option value="">Every department</option>{data.departments.map((d: string) => <option key={d} value={d}>{d}</option>)}</Pick>
      <div className="chips type-chips" role="group" aria-label="Summative types">{TYPE_ORDER.map((t) => {
        const on = typeOn(t);
        return <button key={t} type="button" className="chip" aria-pressed={on} onClick={() => {
          const next = new Set(shown.size ? shown : TYPE_ORDER);
          on ? next.delete(t) : next.add(t);
          to(by, dept, next.size === TYPE_ORDER.length || !next.size ? new Set() : next);
        }}><span className={`type-swatch type-${t}`} />{data.types[t]}</button>;
      })}</div>
    </div>
  );
  const lede = <p className="lede">{by === "course"
    ? "Every summative on its due date in Canvas, course by course. A bar above a course's summatives is a unit, from its first example summative to its last."
    : `Every summative due in Canvas, by ${by === "grade" ? "grade" : "department"}, week by week. A taller column is a busier week, split by type; point at one to see what's due.`}</p>;

  // Time scale: the school year, trimmed to the months with summatives.
  const ys = new Date(`${data.year_start || `${data.year.slice(0, 4)}-08-01`}T00:00:00`);
  const month = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth() + n, 1);
  let start = month(ys, 1), end = month(ys, 11);
  if (items.length) {
    const tMin = items[0].t, tMax = items[items.length - 1].t;
    if (tMin < start.getTime()) start = month(new Date(tMin), 0);
    if (tMax >= end.getTime()) end = month(new Date(tMax), 1);
  }
  const narrow = wrapW < 600;
  const W = Math.max(narrow ? 620 : 760, wrapW), padR = 16;
  const labelW = by === "course" ? (narrow ? 150 : 210) : (narrow ? 92 : 140);
  const PW = W - labelW;
  const x = (t: number) => 6 + ((t - start.getTime()) / (end.getTime() - start.getTime())) * (PW - padR - 6);
  const ROW = by === "course" ? 44 : 40, HEAD = 26, TOP = 30;
  let yy = TOP;
  const rows = lanes.map((l) => { const r = { l, y: yy, h: l.header ? HEAD : ROW }; yy += r.h; return r; });
  const H = yy + 24;
  const now = Date.now();
  const inYear = now > start.getTime() && now < end.getTime();

  // On a phone the chart scrolls sideways: start it at today.
  useLayoutEffect(() => {
    const w = wrapRef.current;
    const k = `${arg}:${wrapW}`;
    if (!w || scrolled.current === k) return;
    scrolled.current = k;
    if (w.scrollWidth > w.clientWidth && inYear) w.scrollLeft = Math.max(0, labelW + x(now) - w.clientWidth * 0.6);
  });

  if (!items.length) return <>{lede}{controls}<div className="sheet pad empty-state"><p>{data.courses.some((c: any) => c.summatives.length) ? "No summatives with due dates match these choices." : "No summatives with due dates in Canvas yet."}</p></div><div ref={wrapRef} /></>;

  const months: Date[] = [];
  for (let m = new Date(start); m < end; m = month(m, 1)) months.push(m);
  // Week columns share one scale, so rows compare.
  let weekMax = 1;
  if (by !== "course") for (const { l } of rows) {
    if (l.header) continue;
    const per = new Map<number, number>();
    for (const i of items) if (l.courses.has(i.c)) { const w = weekOf(i.t); per.set(w, (per.get(w) || 0) + 1); }
    for (const n of per.values()) weekMax = Math.max(weekMax, n);
  }
  const findings: string[] = [];
  const listRows: { lane: string; i: (typeof items)[number] }[] = [];
  const bg: React.ReactNode[] = [], marks: React.ReactNode[] = [], names: React.ReactNode[] = [];
  for (const { l, y: ry, h } of rows) {
    if (l.header) { names.push(<div key={`h${l.header}`} className="tl-name tl-head" style={{ top: ry, height: h }}>{l.header}</div>); continue; }
    bg.push(<rect key={`lane${ry}`} className="lane" x={0} y={ry + 2} width={PW} height={h - 4} />);
    names.push(<div key={`n${ry}`} className={l.muted ? "tl-name muted" : "tl-name"} style={{ top: ry + 2, height: h - 4 }}>{l.course ? <Link to={courseHref(l.course.key)} title={l.label}>{l.label}</Link> : l.label}</div>);
    const mine = items.filter((i) => l.courses.has(i.c));
    if (by !== "course") {
      const weeks = new Map<number, (typeof items)[number][]>();
      for (const i of mine) { const w = weekOf(i.t); if (!weeks.has(w)) weeks.set(w, []); weeks.get(w)!.push(i); }
      let top: [number, number] | null = null;
      const base = ry + h - 5, tall = h - 9;
      for (const [w, its] of weeks) {
        const n = its.length, x0 = x(w) + 0.5, bw = Math.max(3, x(w + 7 * DAY) - x(w) - 2);
        const cs = new Set(its.map((i) => i.c.key)).size;
        const lines = [`Week of ${shortDate(iso(w))}: ${plural(n, "summative")} in ${plural(cs, "course")}`,
          ...its.slice(0, 7).map((i) => `${i.s.name} (${i.c.name}, ${data.types[i.s.type]})`), ...(n > 7 ? [`and ${n - 7} more`] : [])];
        let yTop = base;
        const segs = TYPE_ORDER.map((t) => {
          const k = its.filter((i) => i.s.type === t).length;
          if (!k) return null;
          const sh = (k / weekMax) * tall;
          yTop -= sh;
          return <rect key={t} className={`wk t-${t}`} x={x0} y={yTop} width={bw} height={Math.max(1.5, sh - (sh > 3 ? 1 : 0))} />;
        });
        marks.push(<g key={`wk${ry}-${w}`} className="wk-col" tabIndex={0} role="img" aria-label={lines.join(". ")} {...tip.on(lines)}>
          <rect className="hit" x={x0 - 1} y={ry + 2} width={bw + 2} height={h - 4} />{segs}
        </g>);
        if (!top || n > top[1]) top = [w, n];
        for (const i of its) listRows.push({ lane: l.label, i });
      }
      if (top && top[1] >= 3 && !l.muted) {
        const cs = new Set(mine.filter((i) => weekOf(i.t) === top![0]).map((i) => i.c.key)).size;
        findings.push(`${l.label}: busiest week starts ${shortDate(iso(top[0]))}, with ${plural(top[1], "summative")} in ${plural(cs, "course")}.`);
      }
      continue;
    }
    if (l.course) {
      const sums = l.course.summatives;
      l.course.page.units.forEach((u: any, ui: number) => {
        const ts = (u.examples || []).map((id: any) => sums.find((s: any) => s.id === id)).filter((s: any) => s && s.due_at).map((s: any) => new Date(s.due_at).getTime());
        if (!ts.length) return;
        const lo = Math.min(...ts), hi = Math.max(...ts);
        const x0 = x(lo) - 4, bw = Math.max(8, x(hi) + 4 - x0);
        const name = u.title || `Unit ${ui + 1}`;
        const lines = [`Unit ${ui + 1}: ${u.title || "untitled"}`, `${plural(ts.length, "example summative")}, ${shortDate(iso(lo))} to ${shortDate(iso(hi))}`];
        marks.push(<g key={`u${ry}-${ui}`} className="unit-band" tabIndex={0} role="img" aria-label={`Unit: ${name}`} {...tip.on(lines)}>
          <rect x={x0} y={ry + 3} width={bw} height={14} rx={4} />
          {bw > 40 ? <text className="unit-label" x={x0 + 5} y={ry + 13.5}>{clip(name, Math.floor((bw - 8) / 6))}</text> : null}
        </g>);
      });
    }
    const day = new Map<number, number>();
    const cy = ry + h / 2 + (by === "course" ? 8 : 0);
    for (const i of mine) {
      const dd = Math.floor(i.t / DAY), n = day.get(dd) || 0;
      day.set(dd, n + 1);
      const off = Math.max(-12, Math.min(12, n === 0 ? 0 : (n % 2 ? -1 : 1) * Math.ceil(n / 2) * 7));
      const lines = [i.s.name, `${i.c.name}, ${data.types[i.s.type]}, ${fullDate(i.s.due_at)}`];
      const href = safeUrl(i.s.url);
      marks.push(<a key={`d${ry}-${i.c.key}-${i.s.id}`} href={href || courseHref(i.c.key)} target={href ? "_blank" : undefined} rel="noopener" aria-label={lines.join(", ")}
        onClick={href ? undefined : (e) => { e.preventDefault(); nav(courseHref(i.c.key)); }} {...tip.on(lines)}>
        <circle className="hit" cx={x(i.t)} cy={cy + off} r={9} /><circle className={`dot t-${i.s.type}`} cx={x(i.t)} cy={cy + off} r={5} />
      </a>);
      listRows.push({ lane: l.label, i });
    }
  }
  const notPlaced = by === "course" ? courses.reduce((n: number, c: any) => n + c.page.units.filter((u: any) => !(u.examples || []).some((id: any) => c.summatives.find((s: any) => s.id === id)?.due_at)).length, 0) : 0;
  const notes: string[] = [];
  if (undated) notes.push(`${plural(undated, "summative")} with no due date in Canvas ${undated === 1 ? "isn't" : "aren't"} shown.`);
  if (notPlaced) notes.push(`${plural(notPlaced, "unit")} with no dated example summatives ${notPlaced === 1 ? "isn't" : "aren't"} placed.`);
  if (by === "grade" && lanes.some((l) => l.muted)) notes.push(`Courses with no grade set are in their own row${data.me.lead ? "; set grades under Shared lists, Courses." : "."}`);
  const weeks = new Map<number, typeof listRows>();
  for (const r of listRows) { const w = weekOf(r.i.t); if (!weeks.has(w)) weeks.set(w, []); weeks.get(w)!.push(r); }
  return (
    <>
      {lede}{controls}
      <div className="viz-wrap sheet" ref={wrapRef} onScroll={tip.hide}>
        <div className="tl-row">
          <div className="tl-names" style={{ width: labelW, height: H }}>{names}</div>
          <svg className="viz timeline" viewBox={`0 0 ${PW} ${H}`} width={PW} height={H} role="group" aria-label="Timeline of summatives">
            {months.map((m) => {
              const x0 = x(m.getTime()), x1 = x(month(m, 1).getTime());
              const withYear = m.getMonth() === 0 || m.getTime() === start.getTime();
              return <g key={m.getTime()}><line className="grid" x1={x0} x2={x0} y1={TOP - 6} y2={H - 24} />
                <text className="axis" x={(x0 + x1) / 2} y={16} textAnchor="middle">{m.toLocaleDateString(undefined, withYear ? { month: "short", year: "numeric" } : { month: "short" })}</text></g>;
            })}
            <g>{bg}</g>
            <g>{inYear ? <line className="today" x1={x(now)} x2={x(now)} y1={TOP - 6} y2={H - 20} /> : null}</g>
            {marks}
            {inYear ? <text className="today-label" x={x(now)} y={H - 6} textAnchor="middle">Today</text> : null}
          </svg>
        </div>
        {tip.node}
      </div>
      {findings.length ? <section className="sheet pad"><h3 className="sheet-h">Busiest weeks</h3>
        <ul className="findings">{findings.map((f) => <li key={f}>{f}</li>)}</ul>
        <p className="fine">Counts every summative in Canvas for those courses, so a student sees only the ones in their own classes.</p></section> : null}
      {notes.length ? <p className="fine">{notes.join(" ")}</p> : null}
      <details className="sheet pad"><summary>As a list, week by week</summary>
        <div className="table-wrap"><table className="sums">
          <thead><tr>{["Week of", by === "course" ? "Course" : by === "grade" ? "Grade" : "Department", "Summative", "Type"].map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
          <tbody>{[...weeks.keys()].sort((p, q) => p - q).flatMap((w) => weeks.get(w)!.map((r, j) => (
            <tr key={`${w}-${j}`}><td className="when">{j ? "" : shortDate(iso(w))}</td><td>{r.lane}</td>
              <td><CLink href={r.i.s.url}>{r.i.s.name}</CLink>{by === "course" ? null : <span className="u-muted"> {r.i.c.name}</span>}</td><td>{data.types[r.i.s.type]}</td></tr>
          )))}</tbody>
        </table></div>
      </details>
    </>
  );
}

// --- Connections: start from one course, list item or document ----------------------

const DOC_LABEL: Record<string, string> = { doc: "Doc", sheet: "Sheet", slides: "Slides", form: "Form", drawing: "Drawing", folder: "Folder", file: "File", pdf: "PDF", video: "Video", image: "Image", site: "Site", link: "Link" };
type GNode = { id: string; kind: string; label: string; course?: any; sub?: string; list?: string; url?: string };
type Edge = { weight: number; why: string[] };

function buildGraph(data: any) {
  const nodes = new Map<string, GNode>(), adj = new Map<string, Map<string, Edge>>();
  const node = (id: string, kind: string, label: string, extra: Partial<GNode> = {}) => {
    if (!nodes.has(id)) { nodes.set(id, { id, kind, label, ...extra }); adj.set(id, new Map()); }
  };
  const tie = (a: string, b: string, why?: string) => {
    if (a === b) return;
    for (const [p, q] of [[a, b], [b, a]]) {
      const m = adj.get(p)!;
      const e = m.get(q) || { weight: 0, why: [] };
      e.weight += 1;
      if (why && e.why.indexOf(why) < 0 && e.why.length < 6) e.why.push(why);
      m.set(q, e);
    }
  };
  const ks = kinds(data);
  for (const c of data.courses) node(`c:${c.key}`, "course", c.name, { course: c, sub: [c.code, c.department].filter(Boolean).join(", ") });
  for (const c of data.courses) {
    const cid = `c:${c.key}`;
    c.page.units.forEach((u: any, ui: number) => {
      const unit = u.title || `Unit ${ui + 1}`;
      ks.forEach((k, ki) => {
        for (const ch of checksOf(u, k.id)) {
          const it = itemById(data, ch.id);
          if (!it) continue;
          node(`i:${it.id}`, ki === 0 ? "item0" : "item", it.name, { list: k.name, sub: k.name.replace(/s$/, "") + (it.department ? `, ${it.department}` : "") });
          tie(cid, `i:${it.id}`, unit + (ch.note ? `: ${ch.note}` : ""));
        }
      });
      for (const l of u.links || []) if (byKey(data, l)) tie(cid, `c:${l}`, `“${unit}” connects to ${byKey(data, l).name}`);
      for (const d of u.documents || []) { node(`d:${d.key}`, "doc", d.title, { url: d.url, sub: DOC_LABEL[d.kind] || "Link" }); tie(cid, `d:${d.key}`, `On the unit “${unit}”`); }
    });
  }
  for (const [key, after] of Object.entries<any>(data.prereqs || {})) for (const p of after) {
    if (nodes.has(`c:${key}`) && nodes.has(`c:${p}`)) tie(`c:${key}`, `c:${p}`, `${byKey(data, key).name} comes after ${byKey(data, p).name}`);
  }
  for (const d of data.shared_docs || []) {
    node(`d:${d.key}`, "doc", d.title || "Untitled document", { url: d.url, sub: DOC_LABEL[d.kind] || "Link" });
    for (const k of d.keys) if (nodes.has(`c:${k}`) && !adj.get(`c:${k}`)!.has(`d:${d.key}`)) tie(`c:${k}`, `d:${d.key}`, "Linked in its Canvas course");
  }
  return { nodes, adj };
}

function Shape({ kind, x, y, r }: { kind: string; x: number; y: number; r: number }) {
  if (kind === "course") return <circle className="shape k-course" cx={x} cy={y} r={r} />;
  if (kind === "item0") return <rect className="shape k-item0" x={x - r * 0.8} y={y - r * 0.8} width={r * 1.6} height={r * 1.6} rx={2} transform={`rotate(45 ${x} ${y})`} />;
  if (kind === "item") return <rect className="shape k-item" x={x - r * 0.85} y={y - r * 0.85} width={r * 1.7} height={r * 1.7} rx={3} />;
  return <rect className="shape k-doc" x={x - r * 0.8} y={y - r} width={r * 1.6} height={r * 2} rx={2} />;
}
const Swatch = ({ kind }: { kind: string }) => <svg className="g-swatch" viewBox="0 0 16 16" width={14} height={14} aria-hidden="true"><Shape kind={kind} x={8} y={8} r={6} /></svg>;

export function Graph({ arg }: { arg: string }) {
  const { data } = useCur();
  const nav = useNavigate();
  const g = useMemo(() => buildGraph(data), [data]);
  const trail = useRef<string[]>([]);
  const [wrapRef, wrapW] = useWidth<HTMLDivElement>(700);
  const tip = useTip(wrapRef);
  const [lit, setLit] = useState<string | null>(null);
  const first = (data.me.keys || []).map((k: string) => `c:${k}`).find((id: string) => g.nodes.has(id)) || [...g.nodes.keys()][0];
  const id = g.nodes.has(arg) ? arg : first;
  const lede = <p className="lede"><Help text={`Pick a course, a skill or theme, or a document, and see what it's connected to: the lists its units check, courses its units link to or come after, and documents. Click anything to explore from there.`} /></p>;
  if (!id) return <>{lede}<div className="sheet pad empty-state"><p>There are no courses here yet.</p></div></>;
  if (trail.current[trail.current.length - 1] !== id) {
    const at = trail.current.indexOf(id);
    trail.current = at >= 0 ? trail.current.slice(0, at + 1) : trail.current.concat(id).slice(-6);
  }
  const center = g.nodes.get(id)!;
  const ks = kinds(data);
  const kindLabel = (n: GNode) => (n.kind === "course" ? "Course" : n.kind === "doc" ? "Document" : n.list || "List item");
  const to = (nid: string) => `/curriculum/graph/${enc(nid)}`;
  const groups: [string, (n: GNode) => boolean][] = [["Courses", (n) => n.kind === "course"], ...ks.map((k): [string, (n: GNode) => boolean] => [k.name, (n) => n.list === k.name]), ["Documents", (n) => n.kind === "doc"]];

  const ring1 = [...g.adj.get(id)!.entries()].map(([nid, e]) => ({ n: g.nodes.get(nid)!, e }));
  const order: Record<string, number> = { course: 0, item0: 1, item: 2, doc: 3 };
  ring1.sort((p, q) => order[p.n.kind] - order[q.n.kind] || q.e.weight - p.e.weight || p.n.label.localeCompare(q.n.label));
  const MAX1 = 28, MAX2 = 14;
  const shown1 = ring1.slice(0, MAX1);
  const in1 = new Set(shown1.map((r) => r.n.id));
  const second = new Map<string, string[]>();
  for (const r of shown1) for (const [nid] of g.adj.get(r.n.id)!) {
    if (nid === id || in1.has(nid)) continue;
    if (!second.has(nid)) second.set(nid, []);
    second.get(nid)!.push(r.n.id);
  }
  const ring2 = [...second.entries()].filter(([, via]) => via.length >= 2).map(([nid, via]) => ({ n: g.nodes.get(nid)!, via }))
    .sort((p, q) => q.via.length - p.via.length || p.n.label.localeCompare(q.n.label)).slice(0, MAX2);

  const W = Math.max(340, Math.min(860, wrapW));
  const H = Math.round(Math.max(360, W * 0.78));
  const cx = W / 2, cy = H / 2;
  const small = W < 520;
  const room = W / 2 - (small ? 92 : 150);
  const r1 = Math.min(Math.min(W, H) * (ring2.length ? 0.27 : 0.36), room), r2 = Math.min(Math.min(W, H) * 0.44, small ? W / 2 - 16 : room + 40);
  const pos = new Map<string, [number, number]>([[id, [cx, cy]]]);
  shown1.forEach((r, i) => { const ang = -Math.PI / 2 + (i / Math.max(1, shown1.length)) * Math.PI * 2; pos.set(r.n.id, [cx + r1 * Math.cos(ang), cy + r1 * Math.sin(ang)]); });
  const taken: number[] = [];
  ring2.forEach((r, ri) => {
    let sx = 0, sy = 0;
    for (const v of r.via) { const [px, py] = pos.get(v)!; sx += px - cx; sy += py - cy; }
    let ang = Math.atan2(sy, sx);
    if (!isFinite(ang) || (sx === 0 && sy === 0)) ang = ri * 2.399;
    for (let tries = 0; tries < 24 && taken.some((t) => Math.abs(Math.atan2(Math.sin(ang - t), Math.cos(ang - t))) < 0.22); tries++) ang += 0.23;
    taken.push(ang);
    pos.set(r.n.id, [cx + r2 * Math.cos(ang), cy + r2 * Math.sin(ang)]);
  });
  const edgeCls = (a: string, b: string, base: string) => base + (lit && (a === lit || b === lit) ? " lit" : "");
  const drawNode = (n: GNode, [px, py]: [number, number], ring: number, lines: string[]) => {
    const big = ring === 0;
    let label: React.ReactNode = null;
    if (big || !small || ring === 1) {
      const right = px >= cx - 1;
      const space = big ? W : right ? W - px - 16 : px - 16;
      const n2 = Math.max(6, Math.min(big ? 34 : small ? 14 : ring === 1 ? 24 : 20, Math.floor(space / 6.6)));
      label = <text aria-hidden="true" className={big ? "glabel center" : "glabel"} x={big ? px : px + (right ? 12 : -12)} y={big ? py + 28 : py + 4} textAnchor={big ? "middle" : right ? "start" : "end"}>{clip(n.label, n2)}</text>;
    }
    const t = tip.on(lines);
    // The label sits beside the link, not in it: cut short with "…", it would no longer match the link's name.
    return (
      <g key={n.id} className="gnode-g"><a href={to(n.id)} className={`gnode ring${ring}`} aria-label={`${kindLabel(n)}: ${n.label}${lines[1] ? `. ${lines[1]}` : ""}`}
        onClick={(e) => { e.preventDefault(); tip.hide(); setLit(null); nav(to(n.id)); }}
        onMouseEnter={(e) => { t.onMouseEnter(e); setLit(n.id); }} onFocus={(e) => { t.onFocus(e); setLit(n.id); }}
        onMouseLeave={() => { t.onMouseLeave(); setLit(null); }} onBlur={() => { t.onBlur(); setLit(null); }}>
        <circle className="hit" cx={px} cy={py} r={14} /><Shape kind={n.kind} x={px} y={py} r={big ? 11 : ring === 1 ? 7 : 6} />
      </a>{label}</g>
    );
  };
  const through = (via: string[], max = 3) => `Through ${via.map((v) => g.nodes.get(v)!.label).slice(0, max).join(", ")}${via.length > max ? ` and ${via.length - max} more` : ""}`;
  const listOf = (label: string, rs: typeof ring1) => rs.length ? <div key={label}><h4 className="graph-h">{label} ({rs.length})</h4>
    <ul className="plain graph-list">{rs.map((r) => <li key={r.n.id}><Link to={to(r.n.id)}>{r.n.label}</Link>{r.e.why.length ? <span className="block muted">{clip(r.e.why.join("; "), 220)}</span> : null}</li>)}</ul></div> : null;
  const sections = [listOf("Courses", ring1.filter((r) => r.n.kind === "course")), ...ks.map((k) => listOf(k.name, ring1.filter((r) => r.n.list === k.name))), listOf("Documents", ring1.filter((r) => r.n.kind === "doc"))].filter(Boolean);
  const drafts = data.courses.filter((c: any) => c.page.private).length;
  return (
    <>
      {lede}
      <div className="view-head">
        <label className="inline-pick" htmlFor="gPick">Start from <select id="gPick" value={id} onChange={(e) => nav(to(e.target.value))}>
          {groups.map(([label, test]) => {
            const ns = [...g.nodes.values()].filter(test).filter((n) => n.kind === "course" || g.adj.get(n.id)!.size).sort((p, q) => p.label.localeCompare(q.label));
            return ns.length ? <optgroup key={label} label={label}>{ns.map((n) => <option key={n.id} value={n.id}>{n.label}</option>)}</optgroup> : null;
          })}
        </select></label>
        <div className="legend">
          <span className="legend-item"><Swatch kind="course" />Course</span>
          {ks[0] ? <span className="legend-item"><Swatch kind="item0" />{ks[0].name}</span> : null}
          {ks.length >= 2 ? <span className="legend-item"><Swatch kind="item" />{ks.length > 2 ? "Other lists" : ks[1].name}</span> : null}
          <span className="legend-item"><Swatch kind="doc" />Document</span>
        </div>
      </div>
      {trail.current.length > 1 ? <p className="trail">Path: {trail.current.map((t, i) => {
        const n = g.nodes.get(t);
        if (!n) return null;
        return <span key={t}>{i ? " → " : ""}{t === id ? <strong>{n.label}</strong> : <Link to={to(t)}>{n.label}</Link>}</span>;
      })}</p> : null}
      <div className="graph-split">
        <div className="viz-wrap sheet graph-wrap" ref={wrapRef}>
          <svg className={lit ? "viz graph focusing" : "viz graph"} viewBox={`0 0 ${W} ${H}`} width={W} height={H} role="group" aria-label={`Connections of ${center.label}`}>
            <g className="edges">
              {ring2.flatMap((r) => r.via.map((v) => { const [x1, y1] = pos.get(v)!, [x2, y2] = pos.get(r.n.id)!; return <line key={`${v}>${r.n.id}`} className={edgeCls(v, r.n.id, "edge faint")} x1={x1} y1={y1} x2={x2} y2={y2} />; }))}
              {shown1.map((r) => { const [x2, y2] = pos.get(r.n.id)!; return <line key={r.n.id} className={edgeCls(id, r.n.id, "edge")} x1={cx} y1={cy} x2={x2} y2={y2} strokeWidth={Math.min(4, 1 + r.e.weight * 0.6)} />; })}
            </g>
            {ring2.map((r) => drawNode(r.n, pos.get(r.n.id)!, 2, [r.n.label, through(r.via)]))}
            {shown1.map((r) => drawNode(r.n, pos.get(r.n.id)!, 1, [r.n.label, kindLabel(r.n) + (r.n.sub && r.n.kind !== "course" ? "" : r.n.sub ? `, ${r.n.sub}` : ""), ...r.e.why.slice(0, 2).map((w) => clip(w, 90))]))}
            {drawNode(center, [cx, cy], 0, [center.label, center.sub || kindLabel(center)])}
            {!shown1.length ? <text className="axis" x={cx} y={cy + 52} textAnchor="middle">Nothing connected yet.</text> : null}
          </svg>
          {tip.node}
        </div>
        <section className="sheet pad graph-side">
          <h3 className="sheet-h">{center.label}</h3>
          <p className="u-muted">{center.sub || kindLabel(center)}</p>
          {center.kind === "course" ? <p><Link to={courseHref(center.course.key)}>Open the course page</Link></p> : null}
          {center.kind === "doc" && center.url ? <p><CLink href={center.url}>Open the document</CLink></p> : null}
          {sections}
          {ring2.length ? <><h4 className="graph-h">Also related, through these</h4>
            <ul className="plain graph-list">{ring2.map((r) => <li key={r.n.id}><Link to={to(r.n.id)}>{r.n.label}</Link><span className="block muted">{through(r.via, 99)}</span></li>)}</ul></> : null}
          {!sections.length && !ring2.length ? <p className="u-muted">{center.kind === "course" ? "Nothing yet. Connections come from its units: checks against the shared lists, links to other courses, and documents." : "Nothing yet."}</p> : null}
          {drafts ? <p className="fine">{plural(drafts, "draft page")} from other departments {drafts === 1 ? "isn't" : "aren't"} included until marked ready.</p> : null}
          {ring1.length > MAX1 ? <p className="fine">The picture shows the first {MAX1}; everything is listed here.</p> : null}
        </section>
      </div>
    </>
  );
}

