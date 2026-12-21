import { Button, Check, Chips, Labelled, NumberInput, Select, Sheet, TextInput, plural } from "../../ui/basics";
import { SaveBar } from "../../ui/savebar";
import { useDraft, useUnsavedGuard } from "../../lib/state";
import { BlockPicks, CoursePicker, Locked, useSaveParts } from "./common";
import { useSched, type Duty, type Rule, type Setup } from "./data";

export function Rules() {
  const { D, names } = useSched();
  const rules = useDraft<Rule[]>(D.setup.rules);
  const duties = useDraft<Duty[]>(D.setup.duties);
  const opts = useDraft<Setup["options"]>(D.setup.options);
  const rs = useSaveParts(), ds = useSaveParts(), os = useSaveParts(), ps = useSaveParts();
  useUnsavedGuard(rules.dirty || duties.dirty || opts.dirty);
  const pins = D.setup.pins;

  return (
    <Locked>
      <Sheet title="Rules between courses" hint="For what blocks and rooms can't say: two courses most of the same students take (never together), a pair of semester courses that share a block (always together), Biology and Chemistry labs that share setup.">
        <div className="u-stack">
          {rules.draft.map((r, i) => (
            <div key={i} className="sc-rule">
              <Select auto value={r.kind} aria-label="Kind of rule" onChange={(v) => rules.update((d) => { d[i].kind = v; })}
                options={[["different_block", "Never in the same block"], ["same_block", "Always in the same block"]]} />
              <CoursePicker chosen={r.courses} onChange={(v) => rules.update((d) => { d[i].courses = v; })} />
              <TextInput value={r.note} placeholder="Why (optional)" aria-label="Why" onChange={(v) => rules.update((d) => { d[i].note = v; })} />
              <Button variant="quiet" size="small" aria-label="Remove rule" onClick={() => rules.update((d) => { d.splice(i, 1); })}>Remove</Button>
              {r.courses.length < 2 ? <span className="u-fine">Needs two courses or more</span> : null}
            </div>
          ))}
          {!rules.draft.length ? <p className="u-muted">No rules.</p> : null}
          <div><Button onClick={() => rules.update((d) => { d.push({ kind: "different_block", courses: [], note: "" }); })}>Add a rule</Button></div>
        </div>
        <SaveBar dirty={rules.dirty} saving={rs.saving} error={rs.error} what="changes to the rules" label="Save rules"
          onSave={() => rs.save({ rules: rules.draft.filter((r) => r.courses.length >= 2) })} onDiscard={rules.reset} />
      </Sheet>

      <Sheet title="Study hall and other supervision" hint="Supervision the schedule has to cover. Supervisors aren't given a class at the same time.">
        <div className="u-cards">
          {duties.draft.map((d, i) => (
            <div key={i} className="u-card"><div className="u-card-body">
              <div className="u-form-grid">
                <Labelled label="Name">{(id) => <TextInput id={id} value={d.name} onChange={(v) => duties.update((x) => { x[i].name = v; })} />}</Labelled>
                <Labelled label="People a block">{(id) => <NumberInput id={id} min={0} max={20} value={d.per_block} onChange={(v) => duties.update((x) => { x[i].per_block = v === "" ? 0 : v; })} />}</Labelled>
                <Labelled label="Most blocks a person">{(id) => <NumberInput id={id} min={0} max={D.setup.blocks.length} value={d.max_per_person} onChange={(v) => duties.update((x) => { x[i].max_per_person = v === "" ? 0 : v; })} />}</Labelled>
                <Labelled label="Room" hint="Kept for it while it runs">{(id) => <Select id={id} value={d.room} onChange={(v) => duties.update((x) => { x[i].room = v; })} options={[["", "None"], ...D.setup.rooms.map((r) => [r.id, r.name] as const)]} />}</Labelled>
                <div className="wide u-field"><span className="u-label">In</span><BlockPicks chosen={d.blocks} label="Blocks" onChange={(v) => duties.update((x) => { x[i].blocks = v; })} /><span className="u-hint">Empty means every block</span></div>
                <div className="wide u-field"><span className="u-label">Who can supervise</span><Chips items={D.setup.teachers} chosen={d.staff} label="Who can supervise" text={(t) => t.name} onChange={(v) => duties.update((x) => { x[i].staff = v; })} /></div>
              </div>
              <div className="u-row end"><Button variant="quiet" size="small" onClick={() => duties.update((x) => { x.splice(i, 1); })}>Remove {d.name}</Button></div>
            </div></div>
          ))}
          <div><Button onClick={() => duties.update((x) => { x.push({ id: "", name: "Study hall", per_block: 1, blocks: [], staff: [], max_per_person: 2, room: "" }); })}>Add supervision</Button></div>
        </div>
        <SaveBar dirty={duties.dirty} saving={ds.saving} error={ds.error} what="changes to supervision" label="Save supervision" onSave={() => ds.save({ duties: duties.draft })} onDiscard={duties.reset} />
      </Sheet>

      <Sheet title="Building">
        <div className="u-form-grid">
          <Labelled label="Time to spend" hint={`Seconds, up to ${D.max_time}. Longer can find a better schedule for a big school.`}>{(id) => (
            <NumberInput id={id} min={10} max={D.max_time} value={opts.draft.time_limit} onChange={(v) => opts.update((o) => { o.time_limit = v === "" ? 10 : v; })} />
          )}</Labelled>
          <div className="wide"><Check checked={opts.draft.seniors_first} onChange={(v) => opts.update((o) => { o.seniors_first = v; })}>Older students first when not everyone can have everything</Check></div>
          <div className="wide u-field"><span className="u-label">4-year plans that count</span>
            <Chips items={[{ id: "approved", name: "Approved" }, { id: "submitted", name: "Sent to an advisor" }, { id: "draft", name: "Drafts" }]} chosen={opts.draft.plan_statuses}
              label="Plans that count" text={(x) => x.name} onChange={(v) => opts.update((o) => { o.plan_statuses = v; })} />
          </div>
        </div>
        <SaveBar dirty={opts.dirty} saving={os.saving} error={os.error} onSave={() => os.save({ options: opts.draft })} onDiscard={opts.reset} />
      </Sheet>

      <Sheet title="Pinned sections" hint={pins.length ? "These stay where they are in the next build." : "None. Pin sections from a build to keep them put and rework the rest."}>
        {pins.length ? (
          <div className="u-stack">
            <ul className="sc-plain">{pins.map((p, i) => <li key={i}>{names.course(p.course)} section {p.section}: {[p.block && names.block(p.block), p.teacher && names.teacher(p.teacher), p.room && names.room(p.room)].filter(Boolean).join(", ")}</li>)}</ul>
            <div><Button busy={ps.saving && "Unpinning…"} onClick={() => ps.save({ pins: [] }, `Unpinned ${plural(pins.length, "section")}.`)}>Unpin all</Button></div>
          </div>
        ) : null}
      </Sheet>
    </Locked>
  );
}
