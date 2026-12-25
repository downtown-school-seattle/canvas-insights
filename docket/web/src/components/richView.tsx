// Showing a saved rich-text document, and telling whether one is empty. Kept apart from the
// editor (rich.tsx, which brings TipTap and ProseMirror) so screens that only show text load quickly;
// the editor loads the first time someone edits. RichView draws a saved document with React
// elements, so nothing anyone types can become HTML on someone else's screen.
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { person } from "@/names";
import type { DocNode } from "@/types";

export const SAFE_LINK = /^(https?:\/\/|mailto:)/i;

export function docIsEmpty(doc: DocNode | null | undefined): boolean {
  const walk = (n: DocNode): boolean => (n.type === "text" ? !n.text?.trim() : n.type === "mention" ? false : (n.content || []).every(walk));
  return !doc || walk(doc);
}

// --- Showing a saved document ----------------------------------------------------------------

export function RichView({ doc, className }: { doc: DocNode | null | undefined; className?: string }) {
  if (!doc || docIsEmpty(doc)) return null;
  return <div className={cn("prose-docket", className)}>{(doc.content || []).map((n, i) => <Node key={i} n={n} />)}</div>;
}

function Node({ n }: { n: DocNode }): ReactNode {
  const kids = (n.content || []).map((c, i) => <Node key={i} n={c} />);
  switch (n.type) {
    case "paragraph": return <p>{kids.length ? kids : <br />}</p>;
    case "heading": { const H = (["h1", "h2", "h3"] as const)[(n.attrs?.level || 2) - 1] || "h3"; return <H>{kids}</H>; }
    case "bulletList": return <ul>{kids}</ul>;
    case "orderedList": return <ol start={n.attrs?.start}>{kids}</ol>;
    case "listItem": return <li>{kids}</li>;
    case "taskList": return <ul data-type="taskList">{kids}</ul>;
    case "taskItem": return (
      <li data-checked={!!n.attrs?.checked}>
        <label><input type="checkbox" checked={!!n.attrs?.checked} readOnly disabled aria-label={n.attrs?.checked ? "Done" : "Not done"} /></label>
        <div>{kids}</div>
      </li>
    );
    case "blockquote": return <blockquote>{kids}</blockquote>;
    case "codeBlock": return <pre><code>{kids}</code></pre>;
    case "horizontalRule": return <hr />;
    case "hardBreak": return <br />;
    case "mention": return <span className="mention">@{n.attrs?.label || person(n.attrs?.id || "").name}</span>;
    case "text": {
      let out: ReactNode = n.text;
      for (const m of n.marks || []) {
        if (m.type === "bold") out = <strong>{out}</strong>;
        else if (m.type === "italic") out = <em>{out}</em>;
        else if (m.type === "strike") out = <s>{out}</s>;
        else if (m.type === "underline") out = <u>{out}</u>;
        else if (m.type === "code") out = <code>{out}</code>;
        else if (m.type === "link" && SAFE_LINK.test(m.attrs?.href || "")) out = <a href={m.attrs!.href} target="_blank" rel="noopener noreferrer nofollow">{out}</a>;
      }
      return out;
    }
    default: return kids;
  }
}

