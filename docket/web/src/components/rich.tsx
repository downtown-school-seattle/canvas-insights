// Rich text, as in Asana: descriptions and comments with bold, lists, checklists, links
// and @mentions. The editor is TipTap; what's saved is its document tree (never HTML),
// which the server checks again. RichView draws a saved document with React elements,
// so nothing anyone types can become HTML on someone else's screen.
import { Mention } from "@tiptap/extension-mention";
import { TaskItem, TaskList } from "@tiptap/extension-list";
import { Placeholder } from "@tiptap/extensions";
import { EditorContent, useEditor, type Editor } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import {
  BoldIcon, CodeIcon, Heading2Icon, ItalicIcon, LinkIcon, ListChecksIcon, ListIcon, ListOrderedIcon, QuoteIcon,
  StrikethroughIcon,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { cn } from "@/lib/utils";
import { person } from "@/names";
import type { DocNode } from "@/types";
import { Avatar } from "./common";
import { Button } from "./ui/button";
import { Input } from "./ui/basics";
import { Popover, PopoverContent, PopoverTrigger, Tooltip } from "./ui/menus";

const SAFE_LINK = /^(https?:\/\/|mailto:)/i;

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

// --- @mention suggestions --------------------------------------------------------------------

interface MentionState { items: string[]; index: number; rect: DOMRect | null; command: (a: { id: string; label: string }) => void }

function mentionStore() {
  let state: MentionState | null = null;
  const subs = new Set<() => void>();
  const set = (s: MentionState | null) => { state = s; subs.forEach((f) => f()); };
  return {
    get: () => state, set, subscribe: (f: () => void) => { subs.add(f); return () => { subs.delete(f); }; },
    pick: (i: number) => { const s = state; const e = s?.items[i]; if (s && e) s.command({ id: e, label: person(e).name }); },
  };
}

function MentionMenu({ store }: { store: ReturnType<typeof mentionStore> }) {
  const s = useSyncExternalStore(store.subscribe, store.get);
  if (!s || !s.rect || !s.items.length) return null;
  return createPortal(
    <div role="listbox" aria-label="People to mention"
      className="fixed z-[70] w-64 overflow-hidden rounded-lg border bg-popover p-1 text-popover-foreground shadow-lg animate-in"
      style={{ left: Math.min(s.rect.left, window.innerWidth - 270), top: s.rect.bottom + 6 }}>
      {s.items.map((e, i) => (
        <button key={e} type="button" role="option" aria-selected={i === s.index}
          className={cn("flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[13px]", i === s.index && "bg-muted")}
          onMouseDown={(ev) => { ev.preventDefault(); store.pick(i); }}>
          <Avatar email={e} size="xs" tip={false} /><span className="truncate">{person(e).name}</span>
          <span className="truncate text-xs text-muted-foreground">{e}</span>
        </button>
      ))}
    </div>,
    document.body,
  );
}

// --- The editor -------------------------------------------------------------------------------

export interface RichEditorHandle { editor: Editor | null }

export function RichEditor({
  value, onSave, onSubmit, people, placeholder, editable = true, label, className, toolbar = "focus", autoFocus,
  handle, contentClassName, onEmptyChange,
}: {
  value: DocNode | null; onSave?: (doc: DocNode | null) => void; onSubmit?: (doc: DocNode) => void; people: string[];
  placeholder?: string; editable?: boolean; label: string; className?: string; toolbar?: "focus" | "always" | "never";
  autoFocus?: boolean; handle?: React.MutableRefObject<RichEditorHandle | null>; contentClassName?: string;
  onEmptyChange?: (empty: boolean) => void;
}) {
  const store = useMemo(mentionStore, []);
  const peopleRef = useRef(people);
  peopleRef.current = people;
  const submitRef = useRef(onSubmit);
  submitRef.current = onSubmit;
  const [focused, setFocused] = useState(false);
  const saved = useRef(JSON.stringify(value));

  const editor = useEditor({
    injectCSS: false, // the security headers block injected <style>; styles are in tailwind.css
    editable,
    autofocus: autoFocus ? "end" : false,
    content: value ?? undefined,
    extensions: [
      StarterKit.configure({
        heading: { levels: [1, 2, 3] },
        link: { openOnClick: false, autolink: true, protocols: ["http", "https", "mailto"],
                isAllowedUri: (url) => SAFE_LINK.test(url), HTMLAttributes: { rel: "noopener noreferrer nofollow", target: "_blank" } },
      }),
      TaskList, TaskItem.configure({ nested: true }),
      Placeholder.configure({ placeholder: placeholder || "" }),
      Mention.configure({
        HTMLAttributes: { class: "mention" },
        renderText: ({ node }) => `@${node.attrs.label}`,
        renderHTML: ({ node, options }) => ["span", options.HTMLAttributes, `@${node.attrs.label}`],
        suggestion: {
          items: ({ query }) => {
            const q = query.toLowerCase();
            return peopleRef.current.filter((e) => e.includes(q) || person(e).name.toLowerCase().includes(q)).slice(0, 6);
          },
          render: () => {
            let index = 0;
            return {
              onStart: (p) => { index = 0; store.set({ items: p.items as string[], index, rect: p.clientRect?.() ?? null, command: p.command }); },
              onUpdate: (p) => { index = 0; store.set({ items: p.items as string[], index, rect: p.clientRect?.() ?? null, command: p.command }); },
              onKeyDown: ({ event }) => {
                const s = store.get();
                if (!s || !s.items.length) return false;
                if (event.key === "ArrowDown") { index = (s.index + 1) % s.items.length; store.set({ ...s, index }); return true; }
                if (event.key === "ArrowUp") { index = (s.index - 1 + s.items.length) % s.items.length; store.set({ ...s, index }); return true; }
                if (event.key === "Enter" || event.key === "Tab") { store.pick(s.index); return true; }
                if (event.key === "Escape") { store.set(null); return true; }
                return false;
              },
              onExit: () => store.set(null),
            };
          },
        },
      }),
    ],
    editorProps: {
      attributes: { class: cn("prose-docket min-h-[1.5em] outline-none", contentClassName), "aria-label": label, role: "textbox", "aria-multiline": "true" },
      handleKeyDown: (_view, event) => {
        if (event.key === "Enter" && (event.metaKey || event.ctrlKey) && submitRef.current) {
          const json = editorRef.current?.getJSON() as DocNode | undefined;
          if (json && !docIsEmpty(json)) submitRef.current(json);
          return true;
        }
        return false;
      },
    },
    onFocus: () => setFocused(true),
    onBlur: ({ editor: e }) => {
      setFocused(false);
      if (!onSave) return;
      const json = e.isEmpty ? null : (e.getJSON() as DocNode);
      const text = JSON.stringify(json);
      if (text !== saved.current) { saved.current = text; onSave(json); }
    },
    onUpdate: ({ editor: e }) => onEmptyChange?.(e.isEmpty),
  });
  const editorRef = useRef<Editor | null>(null);
  editorRef.current = editor;
  if (handle) handle.current = { editor };

  // Someone else changed it (or a save came back): show the new text unless typing.
  useEffect(() => {
    if (!editor || editor.isFocused) return;
    const text = JSON.stringify(value);
    if (text !== saved.current) { saved.current = text; editor.commands.setContent(value ?? "", { emitUpdate: false }); }
  }, [editor, value]);
  useEffect(() => { editor?.setEditable(editable); }, [editor, editable]);

  const showBar = editable && (toolbar === "always" || (toolbar === "focus" && focused));
  return (
    <div className={cn("group/editor", className)}>
      <EditorContent editor={editor} />
      {editable && toolbar !== "never" && editor && (
        <div className={cn("mt-1 flex flex-wrap items-center gap-0.5 transition-opacity", showBar ? "opacity-100" : "pointer-events-none h-0 overflow-hidden opacity-0")}
          onMouseDown={(e) => e.preventDefault()}>
          <Tool editor={editor} label="Bold (Ctrl B)" active="bold" run={(c) => c.toggleBold()}><BoldIcon /></Tool>
          <Tool editor={editor} label="Italic (Ctrl I)" active="italic" run={(c) => c.toggleItalic()}><ItalicIcon /></Tool>
          <Tool editor={editor} label="Strikethrough" active="strike" run={(c) => c.toggleStrike()}><StrikethroughIcon /></Tool>
          <Tool editor={editor} label="Code" active="code" run={(c) => c.toggleCode()}><CodeIcon /></Tool>
          <span className="mx-1 h-4 w-px bg-border" />
          <Tool editor={editor} label="Heading" active="heading" run={(c) => c.toggleHeading({ level: 2 })}><Heading2Icon /></Tool>
          <Tool editor={editor} label="Bulleted list" active="bulletList" run={(c) => c.toggleBulletList()}><ListIcon /></Tool>
          <Tool editor={editor} label="Numbered list" active="orderedList" run={(c) => c.toggleOrderedList()}><ListOrderedIcon /></Tool>
          <Tool editor={editor} label="Checklist" active="taskList" run={(c) => c.toggleTaskList()}><ListChecksIcon /></Tool>
          <Tool editor={editor} label="Quote" active="blockquote" run={(c) => c.toggleBlockquote()}><QuoteIcon /></Tool>
          <LinkTool editor={editor} />
        </div>
      )}
      <MentionMenu store={store} />
    </div>
  );
}

function Tool({ editor, label, active, run, children }: {
  editor: Editor; label: string; active: string; run: (c: ReturnType<Editor["chain"]>) => ReturnType<Editor["chain"]>; children: ReactNode;
}) {
  const on = editor.isActive(active);
  return (
    <Tooltip content={label}>
      <Button variant="ghost" size="icon-xs" aria-label={label} aria-pressed={on} className={cn("text-muted-foreground", on && "bg-muted text-foreground")}
        onClick={() => run(editor.chain().focus()).run()}>{children}</Button>
    </Tooltip>
  );
}

function LinkTool({ editor }: { editor: Editor }) {
  const [open, setOpen] = useState(false);
  const [url, setUrl] = useState("");
  return (
    <Popover open={open} onOpenChange={(o) => { setOpen(o); if (o) setUrl(editor.getAttributes("link").href || ""); }}>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="icon-xs" aria-label="Link" aria-pressed={editor.isActive("link")}
          className={cn("text-muted-foreground", editor.isActive("link") && "bg-muted text-foreground")}><LinkIcon /></Button>
      </PopoverTrigger>
      <PopoverContent className="w-80 p-2">
        <form className="flex gap-2" onSubmit={(e) => {
          e.preventDefault();
          const v = url.trim();
          const chain = editor.chain().focus().extendMarkRange("link");
          if (!v) chain.unsetLink().run();
          else if (SAFE_LINK.test(v)) chain.setLink({ href: v }).run();
          else chain.setLink({ href: "https://" + v }).run();
          setOpen(false);
        }}>
          <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" aria-label="Link address" autoFocus />
          <Button type="submit" size="sm">Save</Button>
        </form>
      </PopoverContent>
    </Popover>
  );
}
