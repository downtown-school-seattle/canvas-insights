// Official notes from Blackbaud (notes.py): a short list, each opening to its text.

import { Tag } from "./basics";
import "./notes.css";

export type Note = { sid: number; date: string; group: string; label: string; type: string; author: string; subject: string; text: string };

const shortDate = (d: string) => new Date(d + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });
export const NOTE_TONE: Record<string, "green" | "amber" | "ink" | undefined> = { kudos: "green", behavioral: "amber", learning: "ink", academic: undefined };

export function NoteList({ notes, empty }: { notes: Note[]; empty?: string }) {
  if (!notes.length) return empty ? <p className="u-muted u-small">{empty}</p> : null;
  return (
    <ul className="u-notes">{notes.map((n, i) => <li key={i}>
      <details><summary><Tag tone={NOTE_TONE[n.group]}>{n.label}</Tag>
        <span className="u-note-sub">{n.subject || n.type}</span><span className="u-fine"> {n.author}{n.date ? `, ${shortDate(n.date)}` : ""}</span></summary>
        {n.text ? <p className="u-note-text">{n.text}</p> : null}</details>
    </li>)}</ul>
  );
}
