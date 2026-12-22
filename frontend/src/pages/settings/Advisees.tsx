// Who advises whom: change one at a time or several at once, or paste a
// list exported from the school's information system.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../lib/api";
import { Button, Loading, Notice, plural } from "../../ui/basics";
import { toast } from "../../ui/toast";
import { useSet } from "./kit";

const KEY = "/api/planner/advisees";

export function Advisees() {
  const { data } = useSet();
  const qc = useQueryClient();
  const q = useQuery<any>({ queryKey: [KEY] });
  const [f, setF] = useState({ q: "", adv: "", cls: "" });
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [bulkAdv, setBulkAdv] = useState("");
  const [paste, setPaste] = useState("");
  const [check, setCheck] = useState<any>(null);
  const [busy, setBusy] = useState("");
  const head = <h2 className="sheet-h">Advisees</h2>;
  if (q.isPending) return <section className="sheet pad" id="advisees">{head}<Loading label="Loading students…" /></section>;
  if (q.error) return <section className="sheet pad" id="advisees">{head}<Notice tone="error">{(q.error as Error).message}</Notice></section>;
  const d = q.data;
  if (!d.advisors.length) return <section className="sheet pad" id="advisees">{head}<p className="muted">Add advisors above, then come back here to give each one their advisees.</p></section>;
  const advName = (id: number) => d.advisors.find((a: any) => a.id === id)?.name || "";
  const save = async (body: any, said: string) => {
    try { qc.setQueryData([KEY], await api<any>(KEY, body)); setPicked(new Set()); toast(said); } catch (e) { toast((e as Error).message, { kind: "error" }); }
  };
  const counts: Record<number, number> = {};
  d.students.forEach((s: any) => { (s.advisor_ids.length ? s.advisor_ids : [0]).forEach((a: number) => { counts[a] = (counts[a] || 0) + 1; }); });
  const years = [...new Set<number>(d.students.map((s: any) => s.class_of).filter(Boolean))].sort();
  const list = d.students.filter((s: any) => (!f.q || s.name.toLowerCase().includes(f.q.toLowerCase())) && (!f.cls || String(s.class_of) === f.cls)
    && (!f.adv || (f.adv === "none" ? !s.advisor_ids.length : s.advisor_ids.includes(Number(f.adv)))));
  // Ticks survive filtering: the bulk actions act on every ticked student, and say how many aren't shown.
  const sel = picked;
  const hidden = [...picked].filter((id) => !list.some((s: any) => s.id === id)).length;
  const each = (v: any) => Object.fromEntries([...sel].map((id) => [id, v]));
  const run = async (apply: boolean) => {
    setBusy(apply ? "save" : "check");
    try {
      const out = await api<any>("/api/planner/advisees/import", { text: paste, apply });
      if (apply) { await qc.invalidateQueries({ queryKey: [KEY] }); toast(`Saved ${plural(out.matched.length, "student")}.`); setCheck(null); }
      else setCheck(out);
    } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  const allOn = list.length > 0 && list.every((s: any) => sel.has(s.id));
  return (
    <section className="sheet pad" id="advisees">
      {head}
      <p className="muted">{d.students.length - (counts[0] || 0)} of {plural(d.students.length, "current student")} have an advisor.{counts[0] ? ` ${counts[0]} don't yet.` : ""}</p>
      <div className="tools advisee-tools">
        <div className="search"><input type="search" placeholder="Find a student" aria-label="Find a student" data-filter="" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} /></div>
        <select aria-label="Advisor" data-filter="" value={f.adv} onChange={(e) => setF({ ...f, adv: e.target.value })}>
          <option value="">Every advisor</option><option value="none">No advisor yet ({counts[0] || 0})</option>
          {d.advisors.map((a: any) => <option key={a.id} value={String(a.id)}>{a.name} ({counts[a.id] || 0})</option>)}</select>
        <select aria-label="Class year" data-filter="" value={f.cls} onChange={(e) => setF({ ...f, cls: e.target.value })}>
          <option value="">Every class</option>{years.map((y) => <option key={y} value={String(y)}>Class of {y}</option>)}</select>
      </div>
      <div className="row wrap bulk-advisees">
        <span className="picked">{sel.size ? `${plural(sel.size, "student")} selected${hidden ? `, ${hidden} not shown by these filters` : ""}:` : "Tick students to assign several at once."}</span>
        <select aria-label="Advisor for the selected students" data-filter="" value={bulkAdv} onChange={(e) => setBulkAdv(e.target.value)}>
          <option value="">Choose an advisor</option>{d.advisors.map((a: any) => <option key={a.id} value={String(a.id)}>{a.name}</option>)}</select>
        <Button variant="primary" disabled={!bulkAdv || !sel.size} onClick={() => save({ add: each(Number(bulkAdv)) }, `${advName(Number(bulkAdv))} now advises ${plural(sel.size, "more student")}.`)}>Add</Button>
        <Button disabled={!bulkAdv || !sel.size} onClick={() => save({ remove: each(Number(bulkAdv)) }, `${advName(Number(bulkAdv))} removed from ${plural(sel.size, "student")}.`)}>Remove</Button>
        <Button variant="quiet" disabled={!sel.size} onClick={() => save({ set: each(null) }, `${plural(sel.size, "student")} now have no advisor.`)}>Clear all advisors</Button>
      </div>
      <div className="table-wrap advisee-table"><table>
        <thead><tr><th className="pick-cell"><input type="checkbox" aria-label="Select every student shown" data-filter="" checked={allOn}
          onChange={(e) => { const s = new Set(picked); list.forEach((x: any) => (e.target.checked ? s.add(x.id) : s.delete(x.id))); setPicked(s); }} />{hidden ? <button type="button" className="u-link u-small" onClick={() => setPicked(new Set())}> Clear</button> : null}</th>
          <th>Student</th><th>Class</th><th>Advisors</th></tr></thead>
        <tbody>{list.length ? list.map((s: any) => {
          const others = d.advisors.filter((a: any) => !s.advisor_ids.includes(a.id));
          const nm = (id: number) => advName(id) || (s.advisor_names || {})[id] || "Someone";
          return <tr key={s.id}>
            <td className="pick-cell"><input type="checkbox" aria-label={`Select ${s.name}`} data-filter="" checked={sel.has(s.id)} onChange={(e) => { const x = new Set(picked); e.target.checked ? x.add(s.id) : x.delete(s.id); setPicked(x); }} /></td>
            <th scope="row">{s.name}</th><td>{s.class_of || ""}</td>
            <td><div className="adv-cell">
              {s.advisor_ids.map((id: number) => <span key={id} className="adv-chip">{nm(id)}<button type="button" className="chip-x" aria-label={`Remove ${nm(id)} as ${s.name}'s advisor`}
                onClick={() => save({ remove: { [s.id]: id } }, `${nm(id)} no longer advises ${s.name}.`)}>×</button></span>)}
              {others.length ? <select className="add-adv" aria-label={`Add an advisor for ${s.name}`} data-filter="" value="" onChange={(e) => { if (e.target.value) save({ add: { [s.id]: Number(e.target.value) } }, `${advName(Number(e.target.value))} now advises ${s.name}.`); }}>
                <option value="">{s.advisor_ids.length ? "+ Add" : "Choose an advisor"}</option>{others.map((a: any) => <option key={a.id} value={String(a.id)}>{a.name}</option>)}</select> : null}
            </div></td>
          </tr>;
        }) : <tr><td colSpan={4} className="empty">{d.students.length ? "No students match." : "No current students yet. An admin reads every student from Canvas on the 4-year planner's Students tab."}</td></tr>}</tbody>
      </table></div>
      <details className="paste-box"><summary>Paste a list from your student information system or a spreadsheet</summary>
        <p className="hint">Export advisees with the student's name or email and the advisor's name, copy the rows, and paste them here. A student with two advisors can be on two lines or have both in one line. Each student pasted gets exactly the advisors named. Advisors must be on the list above. You'll see what matched before anything is saved.</p>
        <textarea rows={6} aria-label="Advisees to paste" data-filter="" value={paste} onChange={(e) => setPaste(e.target.value)}
          placeholder={"One student per line: the student, then their advisor or advisors. Names or school emails, separated by a comma or tab.\nmaya.okafor@school.org, Riley Advisor\nLindqvist, Theo, Riley Advisor, Sam Rivera"} />
        <div className="form-foot">
          <Button busy={busy === "check" && "Checking…"} onClick={() => run(false)}>Check the list</Button>
          {data.blackbaud ? <Button busy={busy === "bb" && "Reading Blackbaud…"} onClick={async () => {
            setBusy("bb");
            try { const out = await api<any>("/api/blackbaud/advisees"); setPaste(out.text); toast(`Read ${plural(out.students, "student")} in ${plural(out.groups, "advisory", "advisories")} (${out.year}) from Blackbaud.`);
              setCheck(await api<any>("/api/planner/advisees/import", { text: out.text, apply: false })); }
            catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
          }}>Read advisories from Blackbaud</Button> : null}
        </div>
        {check ? <div aria-live="polite">
          <Notice tone={check.matched.length ? "ok" : "error"}>Ready to save {plural(check.matched.length, "student")}.{check.problems.length ? ` ${plural(check.problems.length, "line")} didn't match:` : ""}</Notice>
          {check.problems.length ? <ul className="plain small problems">{check.problems.slice(0, 30).map((p: any, i: number) => <li key={i}>Line {p.line}: {p.why}. {p.text}</li>)}</ul> : null}
          {check.matched.length ? <Button variant="primary" busy={busy === "save" && "Saving…"} onClick={() => run(true)}>Save {plural(check.matched.length, "student")}</Button> : null}
        </div> : null}
      </details>
    </section>
  );
}
