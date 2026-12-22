import { Button, NumberInput, Sheet, TextInput } from "../../ui/basics";
import { SaveBar } from "../../ui/savebar";
import { useDraft, useUnsavedGuard } from "../../lib/state";
import { BlockPicks, Locked, useSaveParts } from "./common";
import { useSched, type Block, type Room } from "./data";

export function Blocks() {
  const { D } = useSched();
  const blocks = useDraft<Block[]>(D.setup.blocks);
  const rooms = useDraft<Room[]>(D.setup.rooms);
  const bs = useSaveParts();
  const rs = useSaveParts();
  useUnsavedGuard(blocks.dirty || rooms.dirty);

  return (
    <Locked>
      <Sheet flush title="Blocks" hint="The blocks in the rotation, in order. Blocks on the same day share a day name (A and B days, say): a teacher's “most a day” counts within a day.">
        <div className="u-table-wrap">
          <table className="u-table sc-edit sc-blocks">
            <thead><tr><th scope="col">Block</th><th scope="col">Day</th><th scope="col"><span className="u-hide">Order and remove</span></th></tr></thead>
            <tbody>
              {blocks.draft.map((b, i) => (
                <tr key={i}>
                  <td><TextInput value={b.name} onChange={(v) => blocks.update((d) => { d[i].name = v; })} aria-label="Block name" /></td>
                  <td><TextInput className="narrow" value={b.day} placeholder="A" onChange={(v) => blocks.update((d) => { d[i].day = v; })} aria-label={`Day of ${b.name}`} /></td>
                  <td className="u-nowrap">
                    <Button variant="quiet" size="small" icon aria-label={`Move ${b.name} up`} disabled={!i} onClick={() => blocks.update((d) => { [d[i - 1], d[i]] = [d[i], d[i - 1]]; })}>↑</Button>
                    {blocks.draft.length > 1 ? <Button variant="quiet" size="small" onClick={() => blocks.update((d) => { d.splice(i, 1); })} aria-label={`Remove ${b.name}`}>Remove</Button> : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="u-sheet-foot">
          <Button onClick={() => blocks.update((d) => { const n = d.length + 1; let id = String(n); while (d.some((b) => b.id === id)) id += "b"; d.push({ id, name: `Block ${n}`, day: "" }); })}>Add a block</Button>
        </div>
        <SaveBar dirty={blocks.dirty} saving={bs.saving} error={bs.error} what="changes to the blocks" label="Save blocks"
          onSave={() => bs.save({ blocks: blocks.draft })} onDiscard={() => { blocks.reset(); bs.setError(""); }} />
      </Sheet>

      <Sheet flush title="Rooms" hint="Every room classes can meet in, with its seats. Features are words a course can ask for, like lab. A room kept for study hall is set on Rules & study hall.">
        <div className="u-table-wrap">
          <table className="u-table sc-edit sc-rooms">
            <thead><tr><th scope="col">Room</th><th scope="col">Seats</th><th scope="col">Features</th><th scope="col">Not available in</th><th scope="col"><span className="u-hide">Remove</span></th></tr></thead>
            <tbody>
              {rooms.draft.map((r, i) => (
                <tr key={i}>
                  <td><TextInput value={r.name} onChange={(v) => rooms.update((d) => { d[i].name = v; })} aria-label="Room" /></td>
                  <td><NumberInput min={1} max={500} value={r.capacity} onChange={(v) => rooms.update((d) => { d[i].capacity = v === "" ? 0 : v; })} aria-label={`Seats in ${r.name}`} /></td>
                  <td><TextInput value={(r.features || []).join(", ")} placeholder="lab" aria-label={`Features of ${r.name}`}
                    onChange={(v) => rooms.update((d) => { d[i].features = v.split(",").map((x) => x.trim()).filter(Boolean); })} /></td>
                  <td><BlockPicks chosen={r.unavailable} label={`${r.name} not available in`} onChange={(v) => rooms.update((d) => { d[i].unavailable = v; })} /></td>
                  <td><Button variant="quiet" size="small" aria-label={`Remove ${r.name || "room"}`} onClick={() => rooms.update((d) => { d.splice(i, 1); })}>Remove</Button></td>
                </tr>
              ))}
            </tbody>
          </table>
          {!rooms.draft.length ? <p className="u-empty">No rooms yet. Without rooms, sections are placed in blocks only.</p> : null}
        </div>
        <div className="u-sheet-foot">
          <Button onClick={() => rooms.update((d) => { d.push({ id: "", name: "", capacity: 18, features: [], unavailable: [] }); })}>Add a room</Button>
        </div>
        <SaveBar dirty={rooms.dirty} saving={rs.saving} error={rs.error} what="changes to the rooms" label="Save rooms"
          onSave={() => rs.save({ rooms: rooms.draft })} onDiscard={() => { rooms.reset(); rs.setError(""); }} />
      </Sheet>
    </Locked>
  );
}
