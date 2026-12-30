// Advisory planner: next year's advisories, grade by grade, as a board of advisors and their students.
// Drag a student to another advisory (or press Space on them, move with the arrow keys, Space again), or use
// the "Move to" menu on each card on a phone or keyboard. Groups show their size against the target, how many
// are new and how many have a support plan; cards show who would change advisor and any pair to keep apart or
// together. See insights/advisory.py.

import { DndContext, DragOverlay, KeyboardSensor, PointerSensor, useDraggable, useDroppable, useSensor, useSensors, type DragEndEvent, type DragStartEvent } from "@dnd-kit/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "../../lib/api";
import { appName } from "../../lib/boot";
import { remember } from "../../shell/Find";
import { Button, ButtonLink, Check, Empty, Figure, Figures, Labelled, Loading, Notice, NumberInput, PageHead, Select, Sheet, Tag, TextInput, cx, plural } from "../../ui/basics";
import { FieldGroup } from "../../ui/fieldgroup";
import { SidePanel, WithPanel } from "../../ui/panel";
import { Segmented } from "../../ui/pick";
import { Review, Steps } from "../../ui/steps";
import { toast } from "../../ui/toast";
import "./advisory.css";

type Student = { key: string; name: string; grade: number; new: boolean; support: boolean; group: string | null; moves: boolean;
  advisors_now: string[]; pairs: { with: string; kind: "apart" | "together"; broken: boolean }[] };
type Group = { id: string; grade: number; section: string; advisors: number[]; advisor_names: string[]; students: string[];
  size: number; new: number; support: number };
type View = { year: string; years: string[]; config: any; started: boolean; groups: Group[]; students: Student[]; grades: number[];
  pairs: { a: string; b: string; kind: "apart" | "together"; names: string[]; grade: number; broken: boolean }[];
  summary: Record<string, { students: number; unplaced: number; groups: number; over: number; broken: number; moves: number }>;
  advisors: { id: number; name: string }[]; ravenna: boolean; kinds: Record<string, string>; history: { at: string; by: string; what: string }[];
  updated_at?: string; updated_by?: string };

const ord = (n: number) => `${n}${n % 100 >= 11 && n % 100 <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[n % 10] || "th"}`;
const when = (s?: string) => (s ? new Date(s).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "");
const UNPLACED = "unplaced";

export default function Advisory() {
  const qc = useQueryClient();
  const [year, setYear] = useState<string>("");
  const key = ["/api/advisory", year];
  const q = useQuery<View>({ queryKey: key, queryFn: () => api<View>(`/api/advisory${year ? `?year=${encodeURIComponent(year)}` : ""}`) });
  const [grade, setGrade] = useState<number | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { document.title = `Advisory planner · ${appName()}`; remember("Advisory planner"); }, []);
  const d = q.data;
  useEffect(() => { if (d && (grade === null || !d.grades.includes(grade))) setGrade(d.grades[0] ?? null); }, [d, grade]);
  const head = <PageHead kicker="Support" title="Advisory planner" />;
  if (q.isPending) return <>{head}<Loading /></>;
  if (q.error) return <>{head}<Notice tone="error">{(q.error as Error).message}</Notice></>;
  const v = d!;
  const send = async (body: any, said?: string) => {
    setBusy(true);
    try {
      const o = await api<View>("/api/advisory", { year: v.year, ...body });
      qc.setQueryData(["/api/advisory", year], o);
      if (said) toast(said);
      return true;
    } catch (e) { toast((e as Error).message, { kind: "error" }); return false; }
    finally { setBusy(false); }
  };
  const g = grade ?? v.grades[0];
  const sum = v.summary[String(g)];
  const panel = editing ? <GroupPanel v={v} id={editing} onClose={() => setEditing(null)} send={send} grade={g} /> : null;
  return (
    <div className="ad-page">
      {head}
      <div className="u-row between ad-years">
        <Segmented label="School year" value={v.year} onChange={(y) => setYear(y)} options={v.years.map((y, i) => [y, i === 0 ? `${y} (next year)` : `${y} (this year)`] as const)} />
        {v.updated_at ? <span className="u-fine">Last changed {when(v.updated_at)}{v.updated_by ? ` by ${v.updated_by}` : ""}</span> : null}
      </div>
      {!v.started ? <Start v={v} send={send} busy={busy} /> : (
        <WithPanel panel={panel}>
          <div className="u-stack">
            <div className="ad-grades">
              <Segmented label="Grade" value={String(g)} onChange={(x) => { setGrade(Number(x)); setEditing(null); }}
                options={v.grades.map((x) => [String(x), `${ord(x)}${v.summary[String(x)]?.unplaced ? ` · ${v.summary[String(x)].unplaced} to place` : ""}`] as const)} />
            </div>
            {sum ? <Figures>
              <Figure value={sum.students} label={`students in ${ord(g)}`} />
              <Figure value={sum.groups} label="advisories" />
              <Figure value={sum.unplaced} label="not placed yet" hot={!!sum.unplaced} />
              <Figure value={sum.moves} label="would change advisor" />
            </Figures> : null}
            <Board v={v} grade={g} send={send} busy={busy} onEdit={setEditing} />
            <Pairs v={v} grade={g} send={send} />
            <Finish v={v} />
            <Settings v={v} send={send} />
            {v.history.length ? <details className="ad-history"><summary>Recent changes</summary>
              <ul>{v.history.map((h, i) => <li key={i}><span className="u-fine">{when(h.at)}</span> {h.what}{h.by ? <span className="u-fine"> · {h.by}</span> : null}</li>)}</ul>
            </details> : null}
          </div>
        </WithPanel>
      )}
    </div>
  );
}

// --- Starting a year -----------------------------------------------------------------------------

function Start({ v, send, busy }: { v: View; send: (b: any, s?: string) => Promise<boolean>; busy: boolean }) {
  const returning = v.students.filter((s) => s.advisors_now.length).length;
  const fresh = v.students.filter((s) => s.new).length;
  return (
    <Sheet tone="ask" title={`Start ${v.year}'s advisories`}
      hint="Advisories stay together as students move up, so the plan starts from this year's advisors and advisees (Settings → 4-year planner → Advisees). New students wait to be placed.">
      <p>{plural(returning, "returning student")} keep their advisor, moved up a grade{fresh ? <>, and {plural(fresh, "new student")} from Ravenna wait to be placed</> : null}.
        {v.students.length - returning - fresh ? <> {plural(v.students.length - returning - fresh, "student")} with no advisor yet also wait.</> : null}</p>
      <p><Button variant="primary" busy={busy && "Starting…"} onClick={() => void send({ start: true }, "Plan started.")}>Start from this year's advisories</Button></p>
    </Sheet>
  );
}

// --- The board ------------------------------------------------------------------------------------

function Board({ v, grade, send, busy, onEdit }: { v: View; grade: number; send: (b: any, s?: string) => Promise<boolean>; busy: boolean; onEdit: (id: string) => void }) {
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor, { keyboardCodes: { start: ["Space"], cancel: ["Escape"], end: ["Space"] } }));
  const [dragging, setDragging] = useState<Student | null>(null);
  const [adding, setAdding] = useState(false);
  const students = useMemo(() => Object.fromEntries(v.students.map((s) => [s.key, s])) as Record<string, Student>, [v.students]);
  const groups = v.groups.filter((x) => x.grade === grade);
  const unplaced = v.students.filter((s) => s.grade === grade && !s.group);
  const target = v.config.target as number;
  const name = (id: string) => (id === UNPLACED ? "Not placed" : groups.find((x) => x.id === id)?.section || "an advisory");
  const move = (s: Student, to: string) => {
    if ((s.group || UNPLACED) === to) return;
    void send({ move: { key: s.key, group: to === UNPLACED ? null : to } }, `${s.name} to ${name(to)}.`);
  };
  const onStart = (e: DragStartEvent) => setDragging(students[String(e.active.id)] || null);
  const onEnd = (e: DragEndEvent) => {
    const s = dragging;
    setDragging(null);
    if (s && e.over) move(s, String(e.over.id));
  };
  const options: [string, string][] = [[UNPLACED, "Not placed"], ...groups.map((x) => [x.id, `${x.section} (${x.advisor_names.join(", ")})`] as [string, string])];
  return (
    <Sheet flush title={`${ord(grade)} grade advisories`}
      hint={`Drag a student to another advisory, or use Move on their card. The target is ${target} students; change it under Setup.`}>
      <div className="ad-tools">
        {unplaced.length && groups.length ? <Button variant="primary" busy={busy} onClick={() => void send({ place_new: grade }, "Placed. Move anyone as you like.")}>
          Suggest places for {plural(unplaced.length, "student")}</Button> : null}
        <Button onClick={() => setAdding(true)}>Add an advisory</Button>
        <span className="u-fine ad-legend"><Tag tone="mark">New</Tag> from Ravenna · <span className="ad-dot" aria-hidden="true" /> support plan · <em>was …</em> changes advisor</span>
      </div>
      {adding ? <AddGroup v={v} grade={grade} onDone={() => setAdding(false)} send={send} /> : null}
      <DndContext sensors={sensors} onDragStart={onStart} onDragEnd={onEnd} onDragCancel={() => setDragging(null)}
        accessibility={{ announcements: {
          onDragStart: () => `Picked up ${dragging?.name || "a student"}. Use the arrow keys to move to another advisory, space to drop.`,
          onDragOver: ({ over }) => (over ? `Over ${name(String(over.id))}.` : "Not over an advisory."),
          onDragEnd: ({ over }) => (over ? `Dropped in ${name(String(over.id))}.` : "Put back."),
          onDragCancel: () => "Put back.",
        } }}>
        <div className="ad-board">
          {unplaced.length || dragging ? (
            <Column id={UNPLACED} title="Not placed" sub={unplaced.length ? `${plural(unplaced.length, "student")} to place` : "Drop here to take out"} dragging={!!dragging} quiet>
              {unplaced.map((s) => <Card key={s.key} s={s} options={options} onMove={move} canDrag={!busy} />)}
            </Column>
          ) : null}
          {groups.map((x) => (
            <Column key={x.id} id={x.id} title={x.section} sub={x.advisor_names.join(", ")} dragging={!!dragging} onEdit={() => onEdit(x.id)}
              meter={<Meter size={x.size} target={target} />}
              stats={<>{x.new ? <span>{x.new} new</span> : null}{x.support ? <span><span className="ad-dot" aria-hidden="true" /> {x.support} support</span> : null}</>}
              warn={x.size > target ? `${x.size - target} over the target` : ""}>
              {x.students.map((k) => students[k]).filter(Boolean).map((s) => <Card key={s.key} s={s} options={options} onMove={move} canDrag={!busy} />)}
              {!x.students.length ? <p className="u-fine ad-empty">No one yet.</p> : null}
            </Column>
          ))}
          {!groups.length ? <Empty title={`No ${ord(grade)} grade advisories yet`}>Add an advisory for each advisor in this grade, then place the students.</Empty> : null}
        </div>
        <DragOverlay dropAnimation={null}>{dragging ? <div className="ad-card dragging"><strong>{dragging.name}</strong></div> : null}</DragOverlay>
      </DndContext>
    </Sheet>
  );
}

function Meter({ size, target }: { size: number; target: number }) {
  const pct = Math.min(100, (100 * size) / Math.max(1, target));
  return (
    <span className={cx("ad-meter", size > target && "over")} title={`${size} of ${target}`}>
      <span className="ad-meter-bar" aria-hidden="true"><span style={{ width: `${pct}%` }} /></span>
      <span className="ad-meter-n">{size}<span className="u-fine">/{target}</span></span>
    </span>
  );
}

function Column({ id, title, sub, children, dragging, onEdit, meter, stats, warn, quiet }: {
  id: string; title: string; sub: string; children: ReactNode; dragging: boolean; onEdit?: () => void;
  meter?: ReactNode; stats?: ReactNode; warn?: string; quiet?: boolean;
}) {
  const { setNodeRef, isOver } = useDroppable({ id });
  return (
    <section ref={setNodeRef} className={cx("ad-col", quiet && "quiet", dragging && "drop", isOver && "over")} aria-label={`${title}: ${sub}`}>
      <header className="ad-col-head">
        <div className="ad-col-title">
          <h3>{title}</h3>
          {onEdit ? <Button variant="quiet" size="small" onClick={onEdit}>Edit<span className="u-hide"> {title}</span></Button> : null}
        </div>
        <span className="u-small ad-col-sub">{sub}</span>
        {meter || stats ? <div className="ad-col-meta">{meter}<span className="ad-col-stats">{stats}</span></div> : null}
        {warn ? <span className="ad-warn" role="note">{warn}</span> : null}
      </header>
      <ul className="ad-cards">{children}</ul>
    </section>
  );
}

function Card({ s, options, onMove, canDrag }: { s: Student; options: [string, string][]; onMove: (s: Student, to: string) => void; canDrag: boolean }) {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: s.key, disabled: !canDrag });
  const broken = s.pairs.filter((p) => p.broken);
  return (
    <li className={cx("ad-card", isDragging && "ghost", broken.length > 0 && "broken")}>
      <button ref={setNodeRef} type="button" className="ad-card-grip" {...attributes} {...listeners}
        aria-roledescription="student you can drag to another advisory">
        <span className="ad-name">{s.name}{s.support ? <span className="ad-dot" title="Has a support plan or accommodations"><span className="u-hide"> (support plan)</span></span> : null}</span>
        <span className="ad-marks">
          {s.new ? <Tag tone="mark">New</Tag> : null}
          {s.moves ? <em className="u-fine">was {s.advisors_now.join(", ")}</em> : null}
        </span>
        {s.pairs.length ? <span className="ad-pairs">{s.pairs.map((p, i) => (
          <span key={i} className={cx("ad-pair", p.kind, p.broken && "broken")}>{p.broken ? "! " : ""}{p.kind === "apart" ? "Apart from" : "With"} {p.with}</span>
        ))}</span> : null}
      </button>
      <select className="u-select auto ad-move" value="" onChange={(e) => { if (e.target.value) onMove(s, e.target.value); }} aria-label={`Move ${s.name} to another advisory`}>
        <option value="" disabled>Move</option>
        {options.filter(([v]) => v !== (s.group || UNPLACED)).map(([v, t]) => <option key={v} value={v}>{t}</option>)}
      </select>
    </li>
  );
}

// --- Advisories: add, change, take away --------------------------------------------------------------

function AdvisorPicks({ v, chosen, setChosen }: { v: View; chosen: number[]; setChosen: (ids: number[]) => void }) {
  const [find, setFind] = useState("");
  const list = v.advisors.filter((a) => a.name.toLowerCase().includes(find.toLowerCase()));
  return (
    <fieldset className="ad-advisors">
      <legend className="u-label">Advisors</legend>
      {v.advisors.length > 8 ? <TextInput value={find} onChange={setFind} placeholder="Find an advisor" aria-label="Find an advisor" /> : null}
      <div className="ad-advisor-list">
        {list.map((a) => <Check key={a.id} checked={chosen.includes(a.id)} onChange={(on) => setChosen(on ? [...chosen, a.id] : chosen.filter((x) => x !== a.id))}>{a.name}</Check>)}
        {!v.advisors.length ? <p className="u-small">No one is on the Advisors list yet: add advisors on Settings → 4-year planner.</p> : null}
      </div>
    </fieldset>
  );
}

function AddGroup({ v, grade, onDone, send }: { v: View; grade: number; onDone: () => void; send: (b: any, s?: string) => Promise<boolean> }) {
  const [chosen, setChosen] = useState<number[]>([]);
  const [section, setSection] = useState("");
  return (
    <div className="ad-add">
      <AdvisorPicks v={v} chosen={chosen} setChosen={setChosen} />
      <Labelled label="Section name" hint="As Blackbaud will call it. Leave empty for the advisor's last name and the grade.">{(id) => <TextInput id={id} value={section} onChange={setSection} />}</Labelled>
      <span className="u-row">
        <Button variant="primary" disabled={!chosen.length} onClick={async () => { if (await send({ group_add: { grade, advisors: chosen, section } }, "Advisory added.")) onDone(); }}>Add the advisory</Button>
        <Button variant="quiet" onClick={onDone}>Cancel</Button>
      </span>
    </div>
  );
}

function GroupPanel({ v, id, onClose, send, grade }: { v: View; id: string; onClose: () => void; send: (b: any, s?: string) => Promise<boolean>; grade: number }) {
  const g = v.groups.find((x) => x.id === id);
  const [chosen, setChosen] = useState<number[]>(g?.advisors || []);
  const [section, setSection] = useState(g?.section || "");
  useEffect(() => { setChosen(g?.advisors || []); setSection(g?.section || ""); }, [g?.id]);  // eslint-disable-line react-hooks/exhaustive-deps
  if (!g) return <SidePanel title="Not in this plan" onClose={onClose}><p>That advisory isn't in this plan any more.</p></SidePanel>;
  return (
    <SidePanel kicker={`${ord(grade)} grade advisory`} title={g.section} onClose={onClose}
      foot={<span className="u-row between">
        <Button variant="primary" disabled={!chosen.length || !section.trim()} onClick={() => void send({ group_update: { id, advisors: chosen, section } }, "Saved.")}>Save</Button>
        <Button variant="danger" disabled={!!g.size} title={g.size ? "Move its students first" : undefined}
          onClick={async () => { if (await send({ group_remove: id }, "Advisory taken away.")) onClose(); }}>Take away</Button>
      </span>}>
      <div className="u-stack">
        <p className="u-small">{plural(g.size, "student")}{g.new ? `, ${g.new} new` : ""}{g.support ? `, ${g.support} with a support plan` : ""}. When an advisor leaves, choose the new one here: the whole advisory moves to them.</p>
        <Labelled label="Section name">{(i) => <TextInput id={i} value={section} onChange={setSection} />}</Labelled>
        <AdvisorPicks v={v} chosen={chosen} setChosen={setChosen} />
        {g.size ? <p className="u-fine">Only an empty advisory can be taken away.</p> : null}
      </div>
    </SidePanel>
  );
}

// --- Pairs ------------------------------------------------------------------------------------------

function Pairs({ v, grade, send }: { v: View; grade: number; send: (b: any, s?: string) => Promise<boolean> }) {
  const here = v.students.filter((s) => s.grade === grade);
  const pairs = v.pairs.filter((p) => p.grade === grade);
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [kind, setKind] = useState<"apart" | "together">("apart");
  useEffect(() => { setA(""); setB(""); }, [grade]);
  const opts = [["", "Choose a student"] as const, ...here.map((s) => [s.key, s.name] as const)];
  return (
    <Sheet title="Pairs to keep apart or together"
      hint="Twins, or students the school has decided shouldn't share an advisory. Only the pair is kept, never why. Cards show the pair, and flag it if the plan doesn't keep it.">
      {pairs.length ? <ul className="ad-pairlist">{pairs.map((p) => (
        <li key={p.a + p.b} className={cx(p.broken && "broken")}>
          <Tag tone={p.broken ? "red" : p.kind === "apart" ? "ink" : "green"}>{p.broken ? "! " : ""}{v.kinds[p.kind]}</Tag>
          <span>{p.names.join(" and ")}</span>
          {p.broken ? <span className="u-small">{p.kind === "apart" ? "in the same advisory" : "in different advisories"}</span> : null}
          <Button variant="quiet" size="small" onClick={() => void send({ pair_remove: [p.a, p.b] }, "Pair taken off.")}>Take off<span className="u-hide"> {p.names.join(" and ")}</span></Button>
        </li>))}</ul> : <p className="u-small">No pairs in {ord(grade)} grade.</p>}
      <div className="ad-pairform">
        <Labelled label="Student">{(i) => <Select id={i} value={a} onChange={setA} options={opts} />}</Labelled>
        <Segmented label="Keep" small value={kind} onChange={setKind} options={[["apart", "Apart"], ["together", "Together"]]} />
        <Labelled label="And">{(i) => <Select id={i} value={b} onChange={setB} options={opts.filter(([k]) => !k || k !== a)} />}</Labelled>
        <Button disabled={!a || !b} onClick={async () => { if (await send({ pair_add: { a, b, kind } }, "Pair added.")) { setA(""); setB(""); } }}>Add the pair</Button>
      </div>
    </Sheet>
  );
}

// --- Into Blackbaud ----------------------------------------------------------------------------------

function Finish({ v }: { v: View }) {
  const [missing, setMissing] = useState<string[] | null>(null);
  const totals = Object.values(v.summary).reduce((t, s) => ({ unplaced: t.unplaced + s.unplaced, over: t.over + s.over, broken: t.broken + s.broken, moves: t.moves + s.moves }),
    { unplaced: 0, over: 0, broken: 0, moves: 0 });
  const placed = v.students.filter((s) => s.group).length;
  const qs = `year=${encodeURIComponent(v.year)}`;
  const check = async () => {
    try { setMissing((await api<{ missing: string[] }>(`/api/advisory/missing?${qs}`)).missing); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
  };
  return (
    <Sheet title="Into Blackbaud"
      hint="Insights doesn't change Blackbaud. It makes the file Blackbaud's Advisory Enrollment import takes (Core → System tools → Data import → Advisory Groups, by host ID), so the advisory sections need to exist first.">
      <Steps id="adv-out" label="Make the Blackbaud files"
        steps={[
          { key: "check", title: "Check the plan", action: <Button onClick={() => void check()}>Check Blackbaud IDs</Button>, body: <div className="u-stack">
            <Review items={[["Students placed", placed], ["Not placed yet", totals.unplaced], ["Advisories over the target", totals.over],
              ["Pairs the plan doesn't keep", totals.broken], ["Students changing advisor", totals.moves],
              ...(missing ? [["Placed students with no Blackbaud ID (left out of the file)", missing.length] as [string, number]] : [])]}
              note="Every grade is included. Students not placed yet are left out of the file." />
            {missing?.length ? <p className="u-small">No Blackbaud ID yet: {missing.join(", ")}. New students get one when they're imported from Ravenna.</p> : null}
          </div> },
          { key: "files", title: "Download", body: <div className="u-stack">
            <p className="u-small">Import the enrollment file in Blackbaud. Then set each advisory section's advisors from the second file (the import doesn't set advisors), and use the third to tell families about changes.</p>
            <span className="u-row wrap">
              <ButtonLink href={`/api/advisory/export.csv?${qs}&file=advisors`}>Advisors by section</ButtonLink>
              <ButtonLink href={`/api/advisory/export.csv?${qs}&file=changes`}>Who changes advisor ({totals.moves})</ButtonLink>
            </span>
          </div> },
        ]}
        finish={<ButtonLink variant="primary" href={`/api/advisory/export.csv?${qs}&file=enrollment`}>Download the enrollment file</ButtonLink>} />
    </Sheet>
  );
}

function Settings({ v, send }: { v: View; send: (b: any, s?: string) => Promise<boolean> }) {
  const [f, setF] = useState<any>(() => ({ ...v.config }));
  const up = (k: string) => (x: any) => setF((o: any) => ({ ...o, [k]: x }));
  return (
    <Sheet title="Setup" tone="setup" hint="The size to aim for, and the words Blackbaud's import needs. Match an advisory section you already have in Blackbaud.">
      <FieldGroup title="Advisories">
        <Labelled label="Target size" hint="Groups over it are flagged; suggestions fill groups to it first.">{(i) => <NumberInput id={i} min={1} max={40} value={f.target} onChange={up("target")} />}</Labelled>
      </FieldGroup>
      <FieldGroup title="Blackbaud's import">
        <Labelled label="Course code" hint="{grade} is the grade, as in ADV-{grade}.">{(i) => <TextInput id={i} value={f.course_code} onChange={up("course_code")} spellCheck={false} />}</Labelled>
        <Labelled label="Duration (term)">{(i) => <TextInput id={i} value={f.duration} onChange={up("duration")} />}</Labelled>
        <Labelled label="Level">{(i) => <TextInput id={i} value={f.level} onChange={up("level")} />}</Labelled>
      </FieldGroup>
      <p><Button onClick={() => void send({ config: f }, "Saved.")}>Save</Button></p>
    </Sheet>
  );
}
