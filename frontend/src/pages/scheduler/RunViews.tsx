// A build's views. By teacher and Sections can be changed by hand: drag a
// section to another block, or students to another section of the course.
// While dragging, every place it could go says whether it can take it
// (struck through and why, or how many students would come out). Anything
// can also be opened in the side panel and moved from there, without a drag.

import { DndContext, DragOverlay, KeyboardSensor, PointerSensor, useDraggable, useDroppable, useSensor, useSensors, type DragEndEvent, type DragStartEvent } from "@dnd-kit/core";
import { useMemo, useState, type ReactNode } from "react";
import { Button, Select, Sheet, Tag, cx, plural } from "../../ui/basics";
import { PanelSection, SidePanel } from "../../ui/panel";
import { DataTable, Hl } from "../../ui/table";
import { useStored } from "../../lib/state";
import { Tip } from "../../ui/overlay";
import { checkSection, checkStudent, moveSection, moveStudents, secLabel, useAdjust, type Result, type Run, type Section } from "./adjust";
import { useSched } from "./data";

type Adj = ReturnType<typeof useAdjust>;
const useSecs = (res: Result) => useMemo(() => Object.fromEntries(res.sections.map((s) => [s.id, s])) as Record<string, Section>, [res.sections]);

function useDnd() {
  // Space picks up and drops (Enter still opens the thing in the panel).
  return useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor, { keyboardCodes: { start: ["Space"], cancel: ["Escape"], end: ["Space"] } }));
}

// --- By teacher: drag sections between blocks ---------------------------------------------------

export function TeacherGrid({ run, adj, open, canEdit, selected }: { run: Run; adj: Adj; open: (v: string) => void; canEdit: boolean; selected?: string | null }) {
  const { D, names } = useSched();
  const res = run.result;
  const blocks = D.setup.blocks;
  const sensors = useDnd();
  const [dragging, setDragging] = useState<Section | null>(null);
  const secs = useSecs(res);
  const by: Record<string, Record<string, Section[]>> = {};
  res.sections.forEach((s) => { ((by[s.teacher] ||= {})[s.block] ||= []).push(s); });
  const duty: Record<string, Record<string, string[]>> = {};
  (res.duties || []).forEach((d) => d.staff.forEach((t) => { ((duty[t] ||= {})[d.block] ||= []).push(d.name); }));
  const teachers = D.setup.teachers.filter((t) => by[t.id] || duty[t.id]);
  // Teachers in the build who aren't in the setup any more still show.
  Object.keys(by).forEach((tid) => { if (!teachers.some((t) => t.id === tid)) teachers.push({ id: tid, name: by[tid][Object.keys(by[tid])[0]][0].teacher_name } as any); });

  const verdicts = useMemo(() => {
    if (!dragging) return {};
    return Object.fromEntries(blocks.map((b) => [b.id, checkSection(res, D.setup, dragging, b.id)]));
  }, [dragging, blocks, res, D.setup]);

  const onStart = (e: DragStartEvent) => setDragging(secs[String(e.active.id).slice(4)] || null);
  const onEnd = (e: DragEndEvent) => {
    const sec = dragging;
    setDragging(null);
    if (!sec || !e.over) return;
    const [, tid, block] = String(e.over.id).split("|");
    if (tid !== sec.teacher || block === sec.block) return;
    if (verdicts[block]?.bad) return;
    void moveSection(adj, sec, block, names.block);
  };

  return (
    <DndContext sensors={sensors} onDragStart={onStart} onDragEnd={onEnd} onDragCancel={() => setDragging(null)}
      accessibility={{ announcements: {
        onDragStart: () => `Picked up ${dragging ? secLabel(dragging) : "a section"}. Use the arrow keys to move it to another block, space to drop.`,
        onDragOver: ({ over }) => (over ? `Over ${names.block(String(over.id).split("|")[2])}.` : "Not over a block."),
        onDragEnd: ({ over }) => (over ? `Dropped in ${names.block(String(over.id).split("|")[2])}.` : "Put back."),
        onDragCancel: () => "Put back.",
      } }}>
      <section className="u-sheet flush">
        <div className="u-table-wrap">
          <table className="u-table sc-grid">
            <thead><tr><th scope="col">Teacher</th>{blocks.map((b) => <th key={b.id} scope="col">{b.name}{b.day ? <span className="u-fine"> {b.day}</span> : null}</th>)}</tr></thead>
            <tbody>
              {teachers.map((t) => (
                <tr key={t.id} className={dragging && dragging.teacher === t.id ? "sc-drag-row" : undefined}>
                  <th scope="row">{t.name}</th>
                  {blocks.map((b) => (
                    <Cell key={b.id} id={`cell|${t.id}|${b.id}`} active={!!dragging && dragging.teacher === t.id && dragging.block !== b.id} verdict={dragging && dragging.teacher === t.id ? verdicts[b.id] : undefined}>
                      {((by[t.id] || {})[b.id] || []).map((s) => <SecChip key={s.id} s={s} canEdit={canEdit && !adj.busy} current={selected === "section:" + s.id} onOpen={() => open("section:" + s.id)} />)}
                      {((duty[t.id] || {})[b.id] || []).map((n, i) => <div key={i} className="sc-duty">{n}</div>)}
                    </Cell>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <DragOverlay dropAnimation={null}>{dragging ? <div className="sc-sec dragging"><strong>{secLabel(dragging)}</strong><span className="u-fine">{dragging.size} students</span></div> : null}</DragOverlay>
    </DndContext>
  );
}

function Cell({ id, active, verdict, children }: { id: string; active: boolean; verdict?: { bad?: string; lose: string[] }; children: ReactNode }) {
  const { setNodeRef, isOver } = useDroppable({ id, disabled: !active || !!verdict?.bad });
  const state = !active ? "" : verdict?.bad ? "bad" : verdict?.lose.length ? "lose" : "ok";
  return (
    <td ref={setNodeRef} className={cx("sc-cell", state && "drop-" + state, isOver && "over")}>
      {children}
      {active && verdict ? (
        <span className="sc-verdict" title={verdict.bad}>{verdict.bad ? (isOver ? verdict.bad : "Can't go here") : verdict.lose.length ? `${plural(verdict.lose.length, "student")} would come out` : "Can go here"}</span>
      ) : null}
    </td>
  );
}

function SecChip({ s, canEdit, onOpen, current }: { s: Section; canEdit: boolean; onOpen: () => void; current?: boolean }) {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: "sec:" + s.id, disabled: !canEdit });
  return (
    <button ref={setNodeRef} type="button" className={cx("sc-sec", s.size > s.capacity && "over", isDragging && "ghost", canEdit && "draggable", current && "current")} onClick={onOpen}
      {...attributes} {...listeners} aria-roledescription={canEdit ? "section you can drag to another block" : undefined}>
      <strong>{s.name}</strong> <span className="u-fine">{s.n}{s.term !== "Y" ? ` · ${s.term}` : ""}</span>
      <span className="sc-sec-meta">{[s.room_name, `${s.size}/${s.capacity}`].filter(Boolean).join(" · ")}<span className="u-hide"> students</span></span>
    </button>
  );
}

// --- By room ------------------------------------------------------------------------------------

export function RoomGrid({ res, open }: { res: Result; open: (v: string) => void }) {
  const { D } = useSched();
  const blocks = D.setup.blocks;
  const by: Record<string, Record<string, Section[]>> = {};
  res.sections.forEach((s) => { ((by[s.room || "none"] ||= {})[s.block] ||= []).push(s); });
  const rows = D.setup.rooms.map((r) => ({ id: r.id, name: r.name }));
  if (by.none) rows.push({ id: "none", name: "No room" });
  return (
    <section className="u-sheet flush"><div className="u-table-wrap">
      <table className="u-table sc-grid">
        <thead><tr><th scope="col">Room</th>{blocks.map((b) => <th key={b.id} scope="col">{b.name}</th>)}</tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.id}><th scope="row">{r.name}</th>{blocks.map((b) => (
            <td key={b.id} className="sc-cell">{((by[r.id] || {})[b.id] || []).map((s) => (
              <button key={s.id} type="button" className="sc-sec" onClick={() => open("section:" + s.id)}><strong>{secLabel(s)}</strong><span className="sc-sec-meta">{s.teacher_name} · {s.size}</span></button>
            ))}</td>
          ))}</tr>
        ))}</tbody>
      </table>
    </div></section>
  );
}

// --- Students -----------------------------------------------------------------------------------

export function StudentsView({ run, open, selected }: { run: Run; open: (v: string) => void; selected: string | null }) {
  const { D, names } = useSched();
  const res = run.result;
  const secs = useSecs(res);
  const [only, setOnly] = useStored("sched-run-only", "");
  const names2 = run.students || {};
  const rows = Object.keys(res.students).map((sid) => ({ sid, ...res.students[sid], name: names2[sid]?.name || sid, grade: names2[sid]?.grade || 0 }))
    .filter((r) => !only || (only === "unmet" ? r.unmet.length : only === "req" ? r.unmet.some((u) => u.required) : r.alternates.length));
  return (
    <Sheet flush>
      <DataTable id="sched-run-students" rows={rows} rowKey={(r) => r.sid} selected={selected?.startsWith("student:") ? selected.slice(8) : null}
        onOpen={(r) => open("student:" + r.sid)} findText={(r) => r.name} findLabel="Find a student" noun={["student", "students"]}
        tools={<Select auto value={only} onChange={setOnly} aria-label="Show" options={[["", "Everyone"], ["unmet", "Missing a request"], ["req", "Missing a required course"], ["alt", "Given an alternate"]]} />}
        columns={[
          { key: "n", label: "Student", rowHeader: true, sort: (r) => r.name, render: (r) => <><Hl>{r.name}</Hl>{r.grade ? <span className="u-fine"> {r.grade}</span> : null}</> },
          ...D.setup.blocks.map((b) => ({ key: "b" + b.id, label: b.name, render: (r: typeof rows[number]) => <span className="u-small">{r.sections.map((k) => secs[k]).filter((s) => s && s.block === b.id).map((s) => <span key={s.id} style={{ display: "block" }}>{s.name}{s.term !== "Y" ? ` (${s.term})` : ""}</span>)}</span> })),
          { key: "u", label: "Not met, or an alternate", sort: (r) => r.unmet.length * 10 + r.alternates.length, render: (r) => <span className="u-small">
            {r.unmet.map((u) => <span key={u.course} className={u.required ? "sc-unmet req" : "sc-unmet"} title={u.reason} style={{ display: "block" }}>{names.course(u.course)}</span>)}
            {r.alternates.map((a) => <span key={a.asked} className="u-muted" style={{ display: "block" }}>{names.course(a.got)} for {names.course(a.asked)}</span>)}</span> },
        ]} />
    </Sheet>
  );
}

// --- Not met: put students in from here ----------------------------------------------------------

export function UnmetView({ run, adj, open, canEdit }: { run: Run; adj: Adj; open: (v: string) => void; canEdit: boolean }) {
  const { names } = useSched();
  const res = run.result;
  const by: Record<string, { sid: string; required: boolean; reason: string }[]> = {};
  Object.entries(res.students).forEach(([sid, st]) => st.unmet.forEach((u) => { (by[u.course] ||= []).push({ sid, required: u.required, reason: u.reason }); }));
  const courses = Object.keys(by).sort((a, b) => by[b].length - by[a].length);
  if (!courses.length) return <Sheet title="Every request met" hint="Every student got every course they asked for, or an alternate they listed." />;
  return (
    <>
      {courses.map((c) => (
        <Sheet key={c} title={`${names.course(c)}: ${plural(by[c].length, "student")}`}>
          <ul className="sc-unmet-list">
            {by[c].map((u) => (
              <li key={u.sid}>
                <button type="button" className="u-btn quiet small" onClick={() => open("student:" + u.sid)}>{run.students[u.sid]?.name || u.sid}</button>
                {u.required ? <Tag tone="red">Required</Tag> : null}
                <span className="u-muted u-small u-grow">{u.reason}</span>
                {canEdit ? <PutIn run={run} adj={adj} sid={u.sid} course={c} /> : null}
              </li>
            ))}
          </ul>
        </Sheet>
      ))}
    </>
  );
}

/** A select of the course's sections a student could go into. */
function PutIn({ run, adj, sid, course, from = "" }: { run: Run; adj: Adj; sid: string; course: string; from?: string }) {
  const { D, names } = useSched();
  const res = run.result;
  const options = res.sections.filter((s) => s.course === course && s.id !== from).map((s) => {
    const v = checkStudent(res, D.students, sid, from, s);
    return { s, v };
  });
  if (!options.length) return <span className="u-fine">No other section</span>;
  const ok = options.filter((o) => !o.v.bad);
  return (
    <Select auto value="" aria-label={`${from ? "Move" : "Put"} ${run.students[sid]?.name || sid} into a section of ${names.course(course)}`} disabled={adj.busy || !ok.length}
      onChange={(to) => {
        if (!to) return;
        const sec = res.sections.find((x) => x.id === to)!;
        void moveStudents(adj, [sid], from, to, `${run.students[sid]?.name || sid} ${from ? "to" : "into"} ${secLabel(sec)}`);
      }}
      options={[["", ok.length ? (from ? "Move to…" : "Put in…") : "No section fits"], ...options.map((o) => [o.s.id, `${secLabel(o.s)}, ${names.block(o.s.block)} (${o.s.size}/${o.s.capacity})${o.v.bad ? ": " + o.v.bad : o.v.warn ? ": full" : ""}`] as [string, string])]} />
  );
}

// --- Sections: drag students between sections of a course -----------------------------------------

export function SectionsBoard({ run, adj, open, canEdit }: { run: Run; adj: Adj; open: (v: string) => void; canEdit: boolean }) {
  const { D, names } = useSched();
  const res = run.result;
  const sensors = useDnd();
  const [picked, setPicked] = useState<{ sec: string; ids: string[] }>({ sec: "", ids: [] });
  const [dragging, setDragging] = useState<{ sec: Section; ids: string[] } | null>(null);
  const [q, setQ] = useStored("sched-sections-q", "");
  const secs = useSecs(res);
  const groups = useMemo(() => {
    const g: Record<string, Section[]> = {};
    res.sections.forEach((s) => { (g[s.course] ||= []).push(s); });
    return Object.entries(g).sort((a, b) => b[1].length - a[1].length || names.course(a[0]).localeCompare(names.course(b[0]))).filter(([c]) => !q || names.course(c).toLowerCase().includes(q.toLowerCase()) || names.code(c).toLowerCase().includes(q.toLowerCase()));
  }, [res.sections, q, names]);

  const verdict = (to: Section) => {
    if (!dragging || to.course !== dragging.sec.course || to.id === dragging.sec.id) return null;
    const vs = dragging.ids.map((sid) => checkStudent(res, D.students, sid, dragging.sec.id, to));
    const bad = vs.filter((v) => v.bad).length;
    const room = to.capacity - to.size;
    return { bad, all: bad === vs.length, full: dragging.ids.length - bad > room };
  };
  const toggle = (sec: string, sid: string) => setPicked((p) => (p.sec !== sec ? { sec, ids: [sid] } : { sec, ids: p.ids.includes(sid) ? p.ids.filter((x) => x !== sid) : [...p.ids, sid] }));

  const onStart = (e: DragStartEvent) => {
    const [, secId, sid] = String(e.active.id).split("|");
    const sec = secs[secId];
    const ids = picked.sec === secId && picked.ids.includes(sid) ? picked.ids : [sid];
    setDragging({ sec, ids });
  };
  const onEnd = (e: DragEndEvent) => {
    const d = dragging;
    setDragging(null);
    if (!d || !e.over) return;
    const to = secs[String(e.over.id).slice(5)];
    if (!to || to.id === d.sec.id || to.course !== d.sec.course) return;
    const ids = d.ids.filter((sid) => !checkStudent(res, D.students, sid, d.sec.id, to).bad);
    if (!ids.length) return;
    const who = ids.length === 1 ? run.students[ids[0]]?.name || ids[0] : plural(ids.length, "student");
    void moveStudents(adj, ids, d.sec.id, to.id, `${who} to ${secLabel(to)}`).then((ok) => { if (ok) setPicked({ sec: "", ids: [] }); });
  };

  return (
    <DndContext sensors={sensors} onDragStart={onStart} onDragEnd={onEnd} onDragCancel={() => setDragging(null)}>
      <div className="u-row" style={{ marginBottom: 12 }}>
        <input type="search" className="u-input" style={{ maxWidth: 320 }} placeholder="Find a course" aria-label="Find a course" value={q} onChange={(e) => setQ(e.target.value)} />
        {picked.ids.length ? <span className="u-small">{plural(picked.ids.length, "student")} picked in {secLabel(secs[picked.sec])}. Drag any of them to move all. <Button variant="quiet" size="small" onClick={() => setPicked({ sec: "", ids: [] })}>Clear</Button></span> : null}
      </div>
      {groups.map(([course, list]) => (
        <Sheet key={course} title={<>{names.course(course)} <span className="u-fine">{names.code(course)}</span></>}>
          <div className="sc-board">
            {list.map((s) => (
              <SectionBox key={s.id} s={s} verdict={verdict(s)} dragging={!!dragging} onOpen={() => open("section:" + s.id)}>
                {s.students.map((sid) => (
                  <StudentChip key={sid} sec={s.id} sid={sid} name={run.students[sid]?.name || sid} canEdit={canEdit && !adj.busy && list.length > 1}
                    picked={picked.sec === s.id && picked.ids.includes(sid)} onPick={() => toggle(s.id, sid)}
                    ghost={!!dragging && dragging.sec.id === s.id && dragging.ids.includes(sid)} />
                ))}
                {!s.students.length ? <span className="u-fine">No students</span> : null}
              </SectionBox>
            ))}
          </div>
        </Sheet>
      ))}
      <DragOverlay dropAnimation={null}>{dragging ? <span className="sc-stu dragging">{dragging.ids.length === 1 ? run.students[dragging.ids[0]]?.name : plural(dragging.ids.length, "student")}</span> : null}</DragOverlay>
    </DndContext>
  );
}

function SectionBox({ s, verdict, dragging, onOpen, children }: { s: Section; verdict: { bad: number; all: boolean; full: boolean } | null; dragging: boolean; onOpen: () => void; children: ReactNode }) {
  const { D, names } = useSched();
  const target = !!verdict && !verdict.all;
  const { setNodeRef, isOver } = useDroppable({ id: "drop:" + s.id, disabled: !target });
  const state = !verdict ? "" : verdict.all ? "bad" : verdict.bad || verdict.full ? "lose" : "ok";
  void D;
  return (
    <div ref={setNodeRef} className={cx("sc-box", state && "drop-" + state, isOver && "over", dragging && !verdict && "dim")}>
      <div className="sc-box-head">
        <button type="button" className="u-btn quiet small" onClick={onOpen}>{secLabel(s)}</button>
        <span className="u-fine">{names.block(s.block)} · {s.teacher_name}{s.room_name ? ` · ${s.room_name}` : ""}</span>
        <span className={cx("sc-fill", s.size > s.capacity && "over")}>{s.size}/{s.capacity}</span>
      </div>
      {verdict ? <p className="sc-verdict">{verdict.all ? "Clashes for everyone picked" : verdict.bad ? `${verdict.bad} can't come (a clash)` : verdict.full ? "Would be over its seats" : "Can take them"}</p> : null}
      <div className="sc-stus">{children}</div>
    </div>
  );
}

function StudentChip({ sec, sid, name, canEdit, picked, onPick, ghost }: { sec: string; sid: string; name: string; canEdit: boolean; picked: boolean; onPick: () => void; ghost: boolean }) {
  const { attributes, listeners, setNodeRef } = useDraggable({ id: `stu|${sec}|${sid}`, disabled: !canEdit });
  return (
    <button ref={setNodeRef} type="button" className={cx("sc-stu", picked && "picked", ghost && "ghost", canEdit && "draggable")} onClick={onPick}
      {...attributes} {...listeners} aria-pressed={picked} aria-roledescription={canEdit ? "student you can drag to another section" : undefined}>{name}</button>
  );
}

// --- The side panel: a section or a student --------------------------------------------------------

export function RunPanel({ run, adj, which, onClose, open, canEdit }: { run: Run; adj: Adj; which: string; onClose: () => void; open: (v: string) => void; canEdit: boolean }) {
  if (which.startsWith("section:")) return <SectionPanel run={run} adj={adj} id={which.slice(8)} onClose={onClose} open={open} canEdit={canEdit} />;
  if (which.startsWith("student:")) return <StudentPanel run={run} adj={adj} sid={which.slice(8)} onClose={onClose} open={open} canEdit={canEdit} />;
  return null;
}

function SectionPanel({ run, adj, id, onClose, open, canEdit }: { run: Run; adj: Adj; id: string; onClose: () => void; open: (v: string) => void; canEdit: boolean }) {
  const { D, names } = useSched();
  const res = run.result;
  const s = res.sections.find((x) => x.id === id);
  if (!s) return <SidePanel title="Not in this build" onClose={onClose}><p>That section isn't in this build.</p></SidePanel>;
  const others = res.sections.filter((x) => x.course === s.course && x.id !== s.id);
  return (
    <SidePanel kicker={`Section · ${s.code}`} title={secLabel(s)} onClose={onClose}>
      <PanelSection>
        <dl className="u-dl">
          <dt>Block</dt><dd>{names.block(s.block)}</dd>
          <dt>Teacher</dt><dd>{s.teacher_name}</dd>
          <dt>Room</dt><dd>{s.room_name || <span className="u-muted">None</span>}</dd>
          <dt>Students</dt><dd className={s.size > s.capacity ? "sc-hot" : ""}>{s.size} of {s.capacity}</dd>
          {s.term !== "Y" ? <><dt>Runs</dt><dd>{s.term}</dd></> : null}
        </dl>
      </PanelSection>
      {canEdit ? (
        <PanelSection title="Move to another block">
          <div className="sc-block-picks">
            {D.setup.blocks.map((b) => {
              const v = checkSection(res, D.setup, s, b.id);
              const here = b.id === s.block;
              return (
                <Tip key={b.id} text={here ? "Here now" : v.bad || (v.lose.length ? `${v.lose.map((x) => run.students[x]?.name || x).slice(0, 6).join(", ")}${v.lose.length > 6 ? "…" : ""} would come out` : "Can go here")}>
                  <button type="button" className={cx("sc-bpick", here && "here", v.bad && "bad", !v.bad && v.lose.length > 0 && "lose")} disabled={here || !!v.bad || adj.busy}
                    onClick={() => void moveSection(adj, s, b.id, names.block)}>
                    <strong>{b.name}</strong><span className="u-fine">{here ? "Here now" : v.bad ? "Can't" : v.lose.length ? `${v.lose.length} out` : "Fits"}</span>
                  </button>
                </Tip>
              );
            })}
          </div>
        </PanelSection>
      ) : null}
      <PanelSection title={plural(s.students.length, "student")}>
        <ul className="sc-panel-list">
          {s.students.map((sid) => (
            <li key={sid}>
              <button type="button" className="u-btn quiet small" onClick={() => open("student:" + sid)}>{run.students[sid]?.name || sid}</button>
              {canEdit && others.length ? <PutIn run={run} adj={adj} sid={sid} course={s.course} from={s.id} /> : null}
            </li>
          ))}
        </ul>
      </PanelSection>
    </SidePanel>
  );
}

function StudentPanel({ run, adj, sid, onClose, open, canEdit }: { run: Run; adj: Adj; sid: string; onClose: () => void; open: (v: string) => void; canEdit: boolean }) {
  const { D, names } = useSched();
  const res = run.result;
  const st = res.students[sid];
  const secs = useSecs(res);
  if (!st) return <SidePanel title="Not in this build" onClose={onClose}><p>That student wasn't in this build.</p></SidePanel>;
  const who = run.students[sid];
  const mine = st.sections.map((k) => secs[k]).filter(Boolean);
  return (
    <SidePanel kicker={who?.grade ? `Grade ${who.grade}` : "Student"} title={who?.name || sid} onClose={onClose}>
      <PanelSection title="Their schedule">
        <table className="u-table sc-mini">
          <tbody>
            {D.setup.blocks.map((b) => {
              const here = mine.filter((s) => s.block === b.id);
              return (
                <tr key={b.id}><th scope="row">{b.name}</th>
                  <td>{here.length ? here.map((s) => (
                    <div key={s.id} className="sc-mini-sec">
                      <button type="button" className="u-btn quiet small" onClick={() => open("section:" + s.id)}>{secLabel(s)}{s.term !== "Y" ? ` (${s.term})` : ""}</button>
                      <span className="u-fine">{s.teacher_name}{s.room_name ? ` · ${s.room_name}` : ""}</span>
                      {canEdit && res.sections.some((x) => x.course === s.course && x.id !== s.id) ? <PutIn run={run} adj={adj} sid={sid} course={s.course} from={s.id} /> : null}
                    </div>
                  )) : <span className="u-fine">Free</span>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </PanelSection>
      {st.unmet.length ? (
        <PanelSection title="Not met">
          <ul className="sc-panel-list">
            {st.unmet.map((u) => (
              <li key={u.course}>
                <span><strong>{names.course(u.course)}</strong> {u.required ? <Tag tone="red">Required</Tag> : null}<span className="u-fine" style={{ display: "block" }}>{u.reason}</span></span>
                {canEdit ? <PutIn run={run} adj={adj} sid={sid} course={u.course} /> : null}
              </li>
            ))}
          </ul>
        </PanelSection>
      ) : <PanelSection title="Requests"><p className="u-small">Every request met{st.alternates.length ? ", with alternates" : ""}.</p></PanelSection>}
      {st.alternates.length ? (
        <PanelSection title="Given an alternate">
          <ul className="sc-panel-list">{st.alternates.map((a) => <li key={a.asked}>{names.course(a.got)} <span className="u-muted">for {names.course(a.asked)}</span></li>)}</ul>
        </PanelSection>
      ) : null}
    </SidePanel>
  );
}
