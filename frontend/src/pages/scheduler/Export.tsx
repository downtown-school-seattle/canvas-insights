import { Button, ButtonLink, Labelled, Select, Sheet, TextInput } from "../../ui/basics";
import { SaveBar } from "../../ui/savebar";
import { useDraft, useUnsavedGuard } from "../../lib/state";
import { BbCheck } from "./Build";
import { Locked, useSaveParts } from "./common";
import { useSched } from "./data";

const LABELS: Record<string, string> = { sections: "Sections", enrollments: "Student enrollments", requests: "Course requests" };

export function Export() {
  const { D, qs } = useSched();
  const ex = useDraft<any>(D.setup.export);
  const s = useSaveParts();
  useUnsavedGuard(ex.dirty);
  const chosen = D.runs.find((r) => r.chosen);
  const e = ex.draft;
  const text = (label: string, value: string, set: (v: string) => void, hint?: string) => (
    <Labelled label={label} hint={hint}>{(i) => <TextInput id={i} value={value} onChange={set} />}</Labelled>
  );

  return (
    <>
      <Sheet title="Course requests" hint="Every student's requests (alternates after the course they stand in for), for the information system's course request import. No build needed.">
        <ButtonLink variant="primary" href={"/api/scheduler/export/requests.csv" + qs} download="">Download course requests</ButtonLink>
      </Sheet>
      <Sheet title="Schedules" hint={chosen ? `From the chosen build, ${chosen.name}.` : "Choose a build on the Build tab, or download from any build's page."}>
        {chosen ? (
          <div className="u-stack">
            <div className="u-row">
              <ButtonLink href={`/api/scheduler/runs/${chosen.id}/export/sections.csv`} download="">Sections</ButtonLink>
              <ButtonLink href={`/api/scheduler/runs/${chosen.id}/export/enrollments.csv`} download="">Student enrollments</ButtonLink>
              <ButtonLink variant="quiet" href={`/api/scheduler/runs/${chosen.id}/export/grid.csv`} download="">Master grid</ButtonLink>
            </div>
            <BbCheck runId={chosen.id} />
          </div>
        ) : null}
      </Sheet>
      <Locked>
        <Sheet title="How the files are laid out" hint="Match these to the import templates in the school's information system. Changes apply to every download.">
          <div className="u-form-grid">
            {text("School year", e.school_year, (v) => ex.update((d) => { d.school_year = v; }))}
            {text("School level", e.level, (v) => ex.update((d) => { d.level = v; }))}
            {text("Full-year term name", e.terms.Y, (v) => ex.update((d) => { d.terms.Y = v; }))}
            {text("Semester 1 term name", e.terms.S1, (v) => ex.update((d) => { d.terms.S1 = v; }))}
            {text("Semester 2 term name", e.terms.S2, (v) => ex.update((d) => { d.terms.S2 = v; }))}
            {text("A full-year enrollment is a row for each of", (e.year_terms || []).join(", "), (v) => ex.update((d) => { d.year_terms = v.split(",").map((x: string) => x.trim()).filter(Boolean); }), "Comma-separated; empty for one row")}
            {text("Section identifier", e.section_format, (v) => ex.update((d) => { d.section_format = v; }), "{code} and {n} (the section number), e.g. {code}-{n}")}
            {text("Schedule set", e.schedule_set || "", (v) => ex.update((d) => { d.schedule_set = v; }), "Blackbaud's schedule set, for the layout with blocks")}
          </div>
        </Sheet>
        {Object.keys(D.fields).map((kind) => {
          const cols: { header: string; field: string; value: string }[] = e.columns[kind] || [];
          const layouts = Object.entries(D.bb_layouts || {}).filter(([, l]) => l.kind === kind);
          const setCols = (fn: (c: typeof cols) => void) => ex.update((d) => { fn(d.columns[kind]); });
          return (
            <details key={kind} className="u-sheet sc-details" open={kind !== "requests" && !!layouts.length}>
              <summary className="u-sheet-h">{LABELS[kind] || kind} columns</summary>
              <div className="u-sheet-body u-stack">
                {layouts.length ? <div className="u-row">{layouts.map(([k, l]) => (
                  <Button key={k} variant="quiet" onClick={() => setCols((c) => { c.splice(0, c.length, ...l.columns.map(([h, f]) => ({ header: h, field: f, value: "" }))); })}>Use Blackbaud's “{l.name}”</Button>
                ))}</div> : null}
                <div className="u-table-wrap">
                  <table className="u-table sc-edit">
                    <thead><tr><th scope="col">Column name in the file</th><th scope="col">What goes in it</th><th scope="col"><span className="u-hide">Text</span></th><th scope="col"><span className="u-hide">Order</span></th></tr></thead>
                    <tbody>{cols.map((c, i) => (
                      <tr key={i}>
                        <td><TextInput value={c.header} aria-label="Column name" onChange={(v) => setCols((x) => { x[i].header = v; })} /></td>
                        <td><Select value={c.field} aria-label="What goes in it" onChange={(v) => setCols((x) => { x[i].field = v; })} options={Object.entries(D.fields[kind]) as [string, string][]} /></td>
                        <td>{c.field === "fixed" ? <TextInput value={c.value} placeholder="Same in every row" aria-label="Text" onChange={(v) => setCols((x) => { x[i].value = v; })} /> : null}</td>
                        <td className="u-nowrap">
                          <Button variant="quiet" size="small" icon aria-label="Move up" disabled={!i} onClick={() => setCols((x) => { x.splice(i - 1, 0, x.splice(i, 1)[0]); })}>↑</Button>
                          <Button variant="quiet" size="small" aria-label={`Remove ${c.header}`} onClick={() => setCols((x) => { x.splice(i, 1); })}>Remove</Button>
                        </td>
                      </tr>
                    ))}</tbody>
                  </table>
                </div>
                <div><Button onClick={() => setCols((x) => { x.push({ header: "", field: Object.keys(D.fields[kind])[0], value: "" }); })}>Add a column</Button></div>
              </div>
            </details>
          );
        })}
        <SaveBar dirty={ex.dirty} saving={s.saving} error={s.error} what="export settings" onSave={() => s.save({ export: ex.draft })} onDiscard={ex.reset} />
      </Locked>
    </>
  );
}
