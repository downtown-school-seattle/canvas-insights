import { useEffect, useMemo, useState } from "react";
import { Button, Check, Chips, Labelled, NumberInput, Select, Sheet, Tag, TextInput } from "../../ui/basics";
import { PanelSection, SidePanel, WithPanel, usePanel } from "../../ui/panel";
import { SaveBar } from "../../ui/savebar";
import { DataTable, Hl } from "../../ui/table";
import { BlockPicks, Locked } from "./common";
import { TERMS, useSched, type Course } from "./data";
import { useItemEditor } from "./items";
import { SeatBar } from "./Overview";

const blank = (): Course => ({ id: "", code: "", name: "", bb_code: "", term: "Y", sections: 1, sections_max: 1, capacity: 18, min_size: 0, teachers: [],
  blocks: [], prefer_blocks: [], needs: [], rooms: [], spread: true, note: "" });

export function Courses() {
  const { D, names, locked } = useSched();
  const [panel, open, close] = usePanel();
  const [waitFor, setWaitFor] = useState("");
  const [term, setTerm] = useState("");
  const id = panel?.startsWith("course:") ? panel.slice(7) : null;
  const demand = useMemo(() => Object.fromEntries(D.demand.map((d) => [d.course, d])), [D.demand]);
  useEffect(() => {
    if (!waitFor) return;
    const c = D.setup.courses.find((x) => x.name === waitFor);
    if (c) { open("course:" + c.id); setWaitFor(""); }
  }, [D.setup.courses, waitFor, open]);
  const list = D.setup.courses.filter((c) => !term || (term === "none" ? !c.teachers.length : c.term === term));
  const at = id ? list.findIndex((c) => c.id === id) : -1;

  return (
    <WithPanel panel={id ? (
      <CoursePanel key={id} id={id} onClose={close} onSaved={setWaitFor}
        onPrev={at > 0 ? () => open("course:" + list[at - 1].id) : undefined}
        onNext={at >= 0 && at < list.length - 1 ? () => open("course:" + list[at + 1].id) : undefined} />
    ) : null}>
      <Sheet flush title="Courses" hint="What next year offers. Open one to set its sections, seats, teachers, and the blocks and rooms it can use.">
        <DataTable id="sched-courses" rows={list} rowKey={(c) => c.id} selected={id} onOpen={(c) => open("course:" + c.id)}
          findText={(c) => `${c.name} ${c.code} ${c.bb_code}`} findLabel="Find a course" noun={["course", "courses"]}
          tools={<>
            <Select auto value={term} onChange={setTerm} aria-label="Show" options={[["", "Every course"], ["Y", "Full year"], ["S1", "Semester 1"], ["S2", "Semester 2"], ["none", "No teacher yet"]]} />
            {!locked ? <Button variant="primary" onClick={() => open("course:new")}>Add a course</Button> : null}
          </>}
          columns={[
            { key: "n", label: "Course", rowHeader: true, sort: (c) => c.name, render: (c) => <><Hl>{c.name}</Hl> <span className="u-fine"><Hl>{c.code}</Hl></span></> },
            { key: "t", label: "Runs", sort: (c) => c.term, render: (c) => (c.term === "Y" ? "" : <Tag>{TERMS[c.term]}</Tag>) },
            { key: "s", label: "Sections", num: true, sort: (c) => c.sections, render: (c) => (c.sections === c.sections_max ? c.sections : `${c.sections}–${c.sections_max}`) },
            { key: "cap", label: "Seats each", num: true, sort: (c) => c.capacity, render: (c) => c.capacity },
            { key: "d", label: "Asked", num: true, sort: (c) => demand[c.id]?.first || 0, render: (c) => demand[c.id]?.first || "" },
            { key: "f", label: "Full", sort: (c) => (demand[c.id]?.first || 0) / Math.max(1, demand[c.id]?.seats_max || 1), render: (c) => demand[c.id] ? <SeatBar asked={demand[c.id].first} seats={demand[c.id].seats_max} /> : null },
            { key: "w", label: "Taught by", sort: (c) => c.teachers.map((t) => names.teacher(t.id)).join(), render: (c) => c.teachers.length ? <span className="u-small">{c.teachers.map((t) => names.teacher(t.id)).join(", ")}</span> : <Tag tone="red">No teacher</Tag> },
            { key: "b", label: "Only in", render: (c) => <span className="u-small">{c.blocks.map(names.block).join(", ")}</span> },
          ]} />
      </Sheet>
    </WithPanel>
  );
}

function CoursePanel({ id, onClose, onSaved, onPrev, onNext }: { id: string; onClose: () => void; onSaved: (name: string) => void; onPrev?: () => void; onNext?: () => void }) {
  const { D, names } = useSched();
  const ed = useItemEditor<Course>("courses", D.setup.courses, id, blank, () => {}, onClose);
  const c = ed.draft;
  const d = D.demand.find((x) => x.course === id);
  if (ed.missing) return <SidePanel title="Not here any more" onClose={onClose}><p>Someone removed this course.</p></SidePanel>;
  const set = (fn: (c: Course) => void) => ed.update(fn);
  const has = (tid: string) => c.teachers.find((x) => x.id === tid);
  return (
    <SidePanel kicker={ed.isNew ? "New course" : `Course ${c.code}`} title={c.name || "New course"} onClose={onClose} onPrev={ed.dirty ? undefined : onPrev} onNext={ed.dirty ? undefined : onNext}
      foot={<>
        <SaveBar dirty={ed.dirty || ed.isNew} saving={ed.saving} error={ed.error} what="changes" onDiscard={ed.isNew ? onClose : ed.reset}
          onSave={async () => { const ok = await ed.save(); if (ok && ed.isNew) onSaved(c.name); }} label={ed.isNew ? "Add" : "Save"} />
        {!ed.dirty && !ed.isNew ? <Button variant="danger" size="small" onClick={ed.remove}>Remove</Button> : null}
      </>}>
      {d ? (
        <PanelSection title="Requests">
          <p className="u-small">{d.first} asked for it{d.alternate ? `, ${d.alternate} more as an alternate` : ""}; its sections hold {d.seats_max}.</p>
          <SeatBar asked={d.first} seats={d.seats_max} />
        </PanelSection>
      ) : null}
      <PanelSection>
        <Locked>
          <div className="u-form-grid">
            <Labelled label="Code">{(i) => <TextInput id={i} value={c.code} onChange={(v) => set((x) => { x.code = v; })} />}</Labelled>
            <Labelled label="Name">{(i) => <TextInput id={i} value={c.name} onChange={(v) => set((x) => { x.name = v; })} />}</Labelled>
            <Labelled label="Code in the information system" hint="If it differs; used in exports">{(i) => <TextInput id={i} value={c.bb_code} onChange={(v) => set((x) => { x.bb_code = v; })} />}</Labelled>
            <Labelled label="Runs">{(i) => <Select id={i} value={c.term} onChange={(v) => set((x) => { x.term = v; })} options={Object.entries(TERMS) as [string, string][]} />}</Labelled>
            <Labelled label="Sections">{(i) => <NumberInput id={i} min={0} max={20} value={c.sections} onChange={(v) => set((x) => { x.sections = v === "" ? 0 : v; if (x.sections_max < x.sections) x.sections_max = x.sections; })} />}</Labelled>
            <Labelled label="Up to" hint="More only if requests need them">{(i) => <NumberInput id={i} min={0} max={20} value={c.sections_max} onChange={(v) => set((x) => { x.sections_max = v === "" ? 0 : v; })} />}</Labelled>
            <Labelled label="Seats a section">{(i) => <NumberInput id={i} min={1} max={500} value={c.capacity} onChange={(v) => set((x) => { x.capacity = v === "" ? 1 : v; })} />}</Labelled>
            <Labelled label="Smallest it should run" hint="0 for no minimum">{(i) => <NumberInput id={i} min={0} max={500} value={c.min_size} onChange={(v) => set((x) => { x.min_size = v === "" ? 0 : v; })} />}</Labelled>
            <div className="wide u-field">
              <span className="u-label">Who can teach it</span>
              <div className="sc-teacher-picks">
                {D.setup.teachers.map((t) => {
                  const x = has(t.id);
                  return (
                    <span key={t.id} className="sc-tpick">
                      <button type="button" className="u-chip" aria-pressed={!!x} onClick={() => set((cc) => { cc.teachers = x ? cc.teachers.filter((y) => y.id !== t.id) : [...cc.teachers, { id: t.id, max: 20 }]; })}>{t.name}</button>
                      {x ? <NumberInput min={0} max={20} value={x.max === 20 ? "" : x.max} placeholder="any" aria-label={`Most sections for ${t.name}`}
                        onChange={(v) => set((cc) => { const y = cc.teachers.find((z) => z.id === t.id); if (y) y.max = v === "" ? 20 : v; })} /> : null}
                    </span>
                  );
                })}
              </div>
              <span className="u-hint">Tick more than one and the scheduler chooses; the number caps a teacher's sections of it</span>
            </div>
            <div className="wide u-field"><span className="u-label">Only in</span><BlockPicks chosen={c.blocks} label="Only in" onChange={(v) => set((x) => { x.blocks = v; })} /><span className="u-hint">A hard limit</span></div>
            <div className="wide u-field"><span className="u-label">Best in</span><BlockPicks chosen={c.prefer_blocks} label="Best in" onChange={(v) => set((x) => { x.prefer_blocks = v; })} /><span className="u-hint">A preference: Chemistry in blocks 1 and 4 so labs don't need resetting, say</span></div>
            <Labelled label="Needs a room with">{(i) => <TextInput id={i} placeholder="lab" value={(c.needs || []).join(", ")} onChange={(v) => set((x) => { x.needs = v.split(",").map((y) => y.trim()).filter(Boolean); })} />}</Labelled>
            {D.setup.rooms.length ? <div className="wide u-field"><span className="u-label">Only these rooms</span><Chips items={D.setup.rooms} chosen={c.rooms} label="Only these rooms" text={(r) => r.name} onChange={(v) => set((x) => { x.rooms = v; })} /></div> : null}
            <div className="wide"><Check checked={c.spread !== false} onChange={(v) => set((x) => { x.spread = v; })}>Sections in different blocks when possible</Check></div>
            <Labelled label="Note" wide>{(i) => <TextInput id={i} value={c.note} onChange={(v) => set((x) => { x.note = v; })} />}</Labelled>
          </div>
        </Locked>
      </PanelSection>
      {!ed.isNew ? <PanelSection title="Asked for by">
        <p className="u-small">{D.students.filter((s) => s.requests.some((r) => r.course === id)).map((s) => s.name).slice(0, 40).join(", ") || "Nobody yet."}</p>
        {D.students.some((s) => s.requests.some((r) => r.alternates.includes(id))) ? <p className="u-fine">As an alternate: {D.students.filter((s) => s.requests.some((r) => r.alternates.includes(id))).length}</p> : null}
        <p className="u-fine">{names.code(id)}</p>
      </PanelSection> : null}
    </SidePanel>
  );
}
