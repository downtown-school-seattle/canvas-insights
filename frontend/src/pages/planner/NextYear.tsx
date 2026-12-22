// Next year, subject by subject: what's been taken, then the courses that
// usually come next. Click one, or drag it to next year's list; lines run from
// each subject's latest course to its options.

import { useLayoutEffect, useRef, useState } from "react";
import { api } from "../../lib/api";
import { cx, plural } from "../../ui/basics";
import { ColumnActions, PlanState, usePlanAct } from "./Plan";
import { OTHER_LABEL, beforeEntry, credits, fmt, isGoa, nameOf, options, planCourse, subjClass, summerLabel, type Option } from "./util";

export function NextYear({ base, p, col }: { base: any; p: any; col: any }) {
  const act = usePlanAct(p.student.id);
  const can = p.can.plan;
  const locked = col.plan.status === "approved";
  const [summer, setSummer] = useState(false);
  const [where, setWhere] = useState("");
  const [drop, setDrop] = useState<"" | "ready" | "over">("");
  const flow = useRef<HTMLDivElement>(null);
  const items = p.columns.flatMap((c: any) => c.items);
  // A course planned for the summer counts as done when ranking what comes next.
  const summerDone = items.filter((i: any) => i.source === "plan" && i.summer && i.year <= Number(col.year.slice(0, 4)));
  const taken = new Set<string>(items.filter((i: any) => i.status === "earned" || i.status === "current").concat(summerDone, beforeEntry(base)).map((i: any) => (i.code || "").toLowerCase()).filter(Boolean));
  const plannedAll = new Set<string>(items.filter((i: any) => i.source === "plan").map((i: any) => (i.code || "").toLowerCase()).filter(Boolean));
  const nextItems = col.items.filter((i: any) => i.source === "plan");
  const yearItems = nextItems.filter((i: any) => !i.summer), summerItems = nextItems.filter((i: any) => i.summer);
  const save = (courses: any[], said: string) => act(() => api(`/api/planner/students/${p.student.id}/plan`, { year: col.year, courses }), said);
  const add = (c: any) => save(nextItems.map(planCourse).concat([{ code: c.code, name: c.name, subject: c.subject, credits: c.credits, provider: c.provider || "", ...(summer ? { summer: true, where: where.trim() } : {}) }]),
    `${c.name || c.code}${summer ? " added for the summer before " : " added to "}${col.year}.`);
  const remove = (i: any) => save(nextItems.filter((x: any) => x.id !== i.id).map(planCourse), `${nameOf(i)} taken off ${col.year}.`);
  const x = (i: any) => (can && !locked ? <button type="button" className="chip-x" aria-label={`Take ${nameOf(i)} off`} onClick={() => remove(i)}>×</button> : null);

  // Lines from each subject's latest course to its options, once laid out (and again on resize or a <details> opening).
  useLayoutEffect(() => {
    const box = flow.current;
    if (!box) return;
    const draw = () => {
      for (const row of box.querySelectorAll<HTMLElement>(".frow")) {
        const svg = row.querySelector("svg");
        if (!svg) continue;
        while (svg.firstChild) svg.firstChild.remove();
        const from = [...row.querySelectorAll(".fpast .fchip")].pop();
        const tos = row.querySelectorAll(".fnext > .fopts > .fchip, .fnext > .fchip");
        if (!from || !tos.length) continue;
        const rb = row.getBoundingClientRect();
        svg.setAttribute("width", String(rb.width)); svg.setAttribute("height", String(rb.height));
        const a = from.getBoundingClientRect();
        const x1 = a.right - rb.left, y1 = a.top + a.height / 2 - rb.top;
        for (const t of tos) {
          const b = t.getBoundingClientRect();
          const x2 = b.left - rb.left, y2 = b.top + b.height / 2 - rb.top;
          if (x2 <= x1) continue;
          const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
          const mid = (x1 + x2) / 2;
          path.setAttribute("d", `M${x1},${y1} C${mid},${y1} ${mid},${y2} ${x2},${y2}`);
          path.setAttribute("class", t.classList.contains("planned") ? "fline chosen" : "fline");
          svg.append(path);
        }
      }
    };
    let raf = requestAnimationFrame(draw);
    const again = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(draw); };
    window.addEventListener("resize", again);
    box.addEventListener("toggle", again, true);
    return () => { cancelAnimationFrame(raf); window.removeEventListener("resize", again); box.removeEventListener("toggle", again, true); };
  });

  const anyCore = p.requirements.some((r: any) => r.core);
  let divided = false;
  const rows: React.ReactNode[] = [];
  for (const r of p.requirements.filter((x: any) => x.core).concat(p.requirements.filter((x: any) => !x.core))) {
    const history = items.filter((i: any) => i.subject === r.id && (i.status === "earned" || i.status === "current")).sort((a: any, b: any) => a.year - b.year)
      .concat(summerDone.filter((i: any) => i.subject === r.id));
    const here = (summer ? summerItems : yearItems).filter((i: any) => i.subject === r.id);
    const opts = can ? options(base, r.id, taken, plannedAll) : [];
    if (!history.length && !here.length && !opts.length) continue;
    if (anyCore && !divided && !r.core) { rows.push(<div key="divide" className="fgroup">{OTHER_LABEL}</div>); divided = true; }
    const before = history.length ? [] : beforeEntry(base).filter((b) => b.subject === r.id);
    const chip = (o: Option) => (
      <button key={o.c.code} type="button" className={`fchip opt rank-${o.rank} ${subjClass(r.id)}`} draggable data-code={o.c.code} title={o.why || `Add to ${col.year}`}
        aria-label={`Add ${o.c.name} to ${col.year}${o.why ? ` (${o.why})` : ""}`} onClick={() => add(o.c)}
        onDragStart={(e) => { e.dataTransfer.setData("text/plain", o.c.code); e.dataTransfer.effectAllowed = "copy"; setDrop("ready"); }} onDragEnd={() => setDrop("")}>
        <span className="fchip-code">{o.c.code}</span><span className="fchip-name">{o.c.name}</span>
        {o.why ? <span className="fchip-why">{o.why}</span> : <span className="fchip-cr">{isGoa(o.c) ? "GOA, " : ""}{credits(o.c.credits)}</span>}
      </button>
    );
    const top = opts.filter((o) => o.rank === "next"), rest = opts.filter((o) => o.rank !== "next");
    const shown = top.length ? top : rest.slice(0, 3), hidden = top.length ? rest : rest.slice(3);
    rows.push(
      <div key={r.id} className={cx("frow", r.missing > 0 && "needs")} data-subject={r.id}>
        <div className="fsubj"><strong className={subjClass(r.id)}>{r.name}</strong><span className={r.missing > 0 ? "fneed" : "u-muted"}>{r.missing > 0 ? `${fmt(r.missing)} still needed` : "Met"}</span></div>
        <div className="fpast">
          {before.map((b) => <span key={b.code} className={`fchip before ${subjClass(r.id)}`} title={`${b.name}, taken before joining`}><span className="fchip-code">Before joining</span><span className="fchip-name">{b.name}</span></span>)}
          {history.map((i: any, n: number) => <span key={n} className={`fchip ${i.summer ? "summer" : i.status === "current" ? "now" : "done"} ${subjClass(i.subject)}`} title={i.summer ? `${i.name}, planned over the summer` : i.name}>
            <span className="fchip-code">{i.summer ? "Summer" : i.code || ""}</span><span className="fchip-name">{nameOf(i)}</span>
            {i.summer && i.year === Number(col.year.slice(0, 4)) ? x(i) : null}
          </span>)}
          {!before.length && !history.length ? <span className="u-muted u-small">Nothing yet</span> : null}
        </div>
        <div className="fnext">
          {here.length ? <>
            {here.map((i: any) => <span key={i.id || i.code} className={`fchip planned ${subjClass(r.id)}`} data-code={i.code}><span className="fchip-code">{isGoa(i) ? "GOA" : i.code || ""}</span><span className="fchip-name">{nameOf(i)}</span>{x(i)}</span>)}
            {/* A second course in the same subject: seniors often take two sciences or two histories. */}
            {can && opts.length && !locked ? <details className="fmore fanother"><summary>Add another {r.name.toLowerCase()} course</summary><div className="fopts">{opts.map(chip)}</div></details> : null}
          </> : can ? <div className="fopts">{shown.map(chip)}
            {hidden.length ? <details className="fmore"><summary>{plural(hidden.length, "other option")}</summary><div className="fopts">{hidden.map(chip)}</div></details> : null}
          </div> : <span className="u-muted u-small">{summer ? "Nothing over the summer" : "Nothing planned"}</span>}
        </div>
        <svg className="flines" aria-hidden="true" />
      </div>,
    );
  }
  const total = nextItems.reduce((a: number, i: any) => a + i.credits, 0);
  const trayItem = (i: any, where = "") => <li key={i.id || i.code}><span className={`dot ${subjClass(i.subject)}`} aria-hidden="true" /><span className="ftray-name">{nameOf(i)}{where}</span><span className="u-muted">{fmt(i.credits)}</span>{x(i)}</li>;
  return (
    <div>
      <p className="hint flow-hint">{p.can.sample ? "Each row starts with what's been taken so far. Highlighted courses are the usual next step; the rest are open too." : can ? "Each row starts with what you've taken. Highlighted courses are the usual next step; the rest are open to you too. Your advisor approves the final list." : `What this student has taken in each subject, and what's planned for ${col.year}.`}</p>
      <div className="nextyear">
        {can && !locked ? <div className="fmode">
          <span className="u-muted">Adding to:</span>
          <div className="seg" role="group" aria-label="Adding to">
            {([[false, col.year], [true, summerLabel(col)]] as const).map(([s, t]) => <button key={String(s)} type="button" className="chip" aria-pressed={summer === s} onClick={() => setSummer(s)}>{t}</button>)}
          </div>
          {summer ? <><input type="text" maxLength={120} placeholder="Where, e.g. a summer program" aria-label="Where over the summer" value={where} onChange={(e) => setWhere(e.target.value)} />
            <span className="u-muted u-small">For credit, so next year's options move up: Algebra 2 over the summer puts Precalculus next.</span></> : null}
        </div> : null}
        <div className="flow" ref={flow}>
          <div className="flow-head" aria-hidden="true"><span>Requirement</span><span>Taken and taking</span><span>{summer ? summerLabel(col) : "Next year"}</span></div>
          {rows}
        </div>
        <aside className={cx("ftray", drop === "ready" && "drop-ready", drop === "over" && "drop-ready drop-over")} aria-label={`${col.year} plan`}
          onDragOver={can ? (e) => { e.preventDefault(); setDrop("over"); } : undefined} onDragLeave={can ? () => setDrop("ready") : undefined}
          onDrop={can ? (e) => { e.preventDefault(); setDrop(""); const c = (base.catalog || []).find((y: any) => y.code === e.dataTransfer.getData("text/plain")); if (c) add(c); } : undefined}>
          <h3>Grade {col.grade}, {col.year}</h3>
          <p className="u-muted">{credits(total)}{can ? ". Click a course, or drag it here." : ""}</p>
          {summerItems.length ? <><p className="ftray-sub">{summerLabel(col)}</p><ul className="ftray-list pl-plain">{summerItems.map((i: any) => trayItem(i, i.where ? ` (${i.where})` : ""))}</ul><p className="ftray-sub">During {col.year}</p></> : null}
          <ul className="ftray-list pl-plain">{yearItems.length ? yearItems.map((i: any) => trayItem(i, isGoa(i) ? " (GOA)" : "")) : <li className="u-muted">Nothing yet.</li>}</ul>
          <PlanState p={p} col={col} />
          <ColumnActions base={base} p={p} col={col} />
        </aside>
      </div>
    </div>
  );
}
