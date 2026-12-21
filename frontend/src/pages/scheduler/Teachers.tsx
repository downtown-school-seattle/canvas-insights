import { useEffect, useMemo, useState } from "react";
import { Button, Labelled, NumberInput, Select, Sheet, Tag, TextInput } from "../../ui/basics";
import { PanelSection, SidePanel, WithPanel, usePanel } from "../../ui/panel";
import { SaveBar } from "../../ui/savebar";
import { DataTable, Hl } from "../../ui/table";
import { BlockPicks, Locked } from "./common";
import { useSched, type Teacher } from "./data";
import { useItemEditor } from "./items";

const blank = (n: number): Teacher => ({ id: "", name: "", email: "", host_id: "", max_sections: n, max_per_day: 0, unavailable: [], prefer_free: [], home_room: "", note: "" });

export function Teachers() {
  const { D, names, locked } = useSched();
  const [panel, open, close] = usePanel();
  const [waitFor, setWaitFor] = useState("");
  const teaching = useMemo(() => {
    const t: Record<string, string[]> = {};
    D.setup.courses.forEach((c) => c.teachers.forEach((x) => { (t[x.id] = t[x.id] || []).push(c.name); }));
    return t;
  }, [D.setup.courses]);
  const id = panel?.startsWith("teacher:") ? panel.slice(8) : null;
  useEffect(() => {
    if (!waitFor) return;
    const t = D.setup.teachers.find((x) => x.name === waitFor);
    if (t) { open("teacher:" + t.id); setWaitFor(""); }
  }, [D.setup.teachers, waitFor, open]);
  const list = D.setup.teachers;
  const at = id ? list.findIndex((t) => t.id === id) : -1;

  return (
    <WithPanel panel={id ? (
      <TeacherPanel key={id} id={id} teaching={teaching} onClose={close} onSaved={(name) => setWaitFor(name)}
        onPrev={at > 0 ? () => open("teacher:" + list[at - 1].id) : undefined}
        onNext={at >= 0 && at < list.length - 1 ? () => open("teacher:" + list[at + 1].id) : undefined} />
    ) : null}>
      <Sheet flush title="Teachers" hint="Everyone who teaches or supervises study hall next year. Open one to change what they can do; which courses each teaches is set on Courses.">
        <DataTable id="sched-teachers" rows={list} rowKey={(t) => t.id} selected={id} onOpen={(t) => open("teacher:" + t.id)}
          findText={(t) => `${t.name} ${t.email}`} findLabel="Find a teacher" noun={["teacher", "teachers"]}
          tools={!locked ? <Button variant="primary" onClick={() => open("teacher:new")}>Add a teacher</Button> : null}
          empty="No teachers yet. Add them here, or start the year from this year's courses on the Overview."
          columns={[
            { key: "n", label: "Teacher", rowHeader: true, sort: (t) => t.name, render: (t) => <><Hl>{t.name}</Hl>{t.note ? <span className="u-fine" style={{ display: "block" }}>{t.note}</span> : null}</> },
            { key: "c", label: "Courses", sort: (t) => (teaching[t.id] || []).length, render: (t) => (teaching[t.id] || []).length ? <span className="u-small">{teaching[t.id].join(", ")}</span> : <Tag tone="amber">None yet</Tag> },
            { key: "m", label: "Most sections", num: true, sort: (t) => t.max_sections, render: (t) => t.max_sections || <span className="u-muted">Supervision only</span> },
            { key: "a", label: "Away", sort: (t) => t.unavailable.length, render: (t) => <span className="u-small">{t.unavailable.map(names.block).join(", ")}</span> },
            { key: "r", label: "Home room", sort: (t) => names.room(t.home_room), render: (t) => (t.home_room ? names.room(t.home_room) : "") },
          ]} />
      </Sheet>
    </WithPanel>
  );
}

function TeacherPanel({ id, teaching, onClose, onSaved, onPrev, onNext }: { id: string; teaching: Record<string, string[]>; onClose: () => void; onSaved: (name: string) => void; onPrev?: () => void; onNext?: () => void }) {
  const { D } = useSched();
  const n = D.setup.blocks.length;
  const ed = useItemEditor<Teacher>("teachers", D.setup.teachers, id, () => blank(n), () => {}, onClose);
  const t = ed.draft;
  if (ed.missing) return <SidePanel title="Not here any more" onClose={onClose}><p>Someone removed this teacher.</p></SidePanel>;
  return (
    <SidePanel kicker={ed.isNew ? "New teacher" : "Teacher"} title={t.name || "New teacher"} onClose={onClose} onPrev={ed.dirty ? undefined : onPrev} onNext={ed.dirty ? undefined : onNext}
      foot={<>
        <SaveBar dirty={ed.dirty || ed.isNew} saving={ed.saving} error={ed.error} what="changes" onDiscard={ed.isNew ? onClose : ed.reset}
          onSave={async () => { const ok = await ed.save(); if (ok && ed.isNew) onSaved(t.name); }} label={ed.isNew ? "Add" : "Save"} />
        {!ed.dirty && !ed.isNew ? <Button variant="danger" size="small" onClick={ed.remove}>Remove</Button> : null}
      </>}>
      <Locked>
        <div className="u-form-grid">
          <Labelled label="Name">{(i) => <TextInput id={i} value={t.name} onChange={(v) => ed.update((d) => { d.name = v; })} />}</Labelled>
          <Labelled label="Email">{(i) => <TextInput id={i} type="email" value={t.email} onChange={(v) => ed.update((d) => { d.email = v; })} />}</Labelled>
          <Labelled label="ID in the information system" hint="For the sections export">{(i) => <TextInput id={i} value={t.host_id} onChange={(v) => ed.update((d) => { d.host_id = v; })} />}</Labelled>
          <Labelled label="Most sections" hint="0 for supervision only">{(i) => <NumberInput id={i} min={0} max={n} value={t.max_sections} onChange={(v) => ed.update((d) => { d.max_sections = v === "" ? 0 : v; })} />}</Labelled>
          <Labelled label="Most a day" hint="0 for no limit">{(i) => <NumberInput id={i} min={0} max={n} value={t.max_per_day || 0} onChange={(v) => ed.update((d) => { d.max_per_day = v === "" ? 0 : v; })} />}</Labelled>
          <Labelled label="Home room" hint="Their sections go here when they can">{(i) => (
            <Select id={i} value={t.home_room} onChange={(v) => ed.update((d) => { d.home_room = v; })} options={[["", "None"], ...D.setup.rooms.map((r) => [r.id, r.name] as const)]} />
          )}</Labelled>
          <div className="wide u-field"><span className="u-label">Can't teach in</span><BlockPicks chosen={t.unavailable} label="Can't teach in" onChange={(v) => ed.update((d) => { d.unavailable = v; })} /><span className="u-hint">Part-time days, another role, a standing commitment</span></div>
          <div className="wide u-field"><span className="u-label">Would like free</span><BlockPicks chosen={t.prefer_free} label="Would like free" onChange={(v) => ed.update((d) => { d.prefer_free = v; })} /><span className="u-hint">Kept free when it costs students nothing, e.g. for a later start</span></div>
          <Labelled label="Note" wide>{(i) => <TextInput id={i} value={t.note} onChange={(v) => ed.update((d) => { d.note = v; })} />}</Labelled>
        </div>
      </Locked>
      {(teaching[id] || []).length ? <PanelSection title="Teaches"><p className="u-small">{teaching[id].join(", ")}</p></PanelSection> : null}
    </SidePanel>
  );
}
