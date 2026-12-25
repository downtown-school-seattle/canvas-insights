// Tasks from meeting notes: paste notes, check the action items Docket found (who and when
// included), then add them to a project. Docket reads the notes with plain rules on the server;
// nothing is kept, and nothing is made until "Add tasks".
import { ArrowLeftIcon, ListChecksIcon, NotebookPenIcon } from "lucide-react";
import { useState } from "react";
import { post } from "@/api";
import { refresh } from "@/data";
import { useNames } from "@/names";
import { Link, navigate, usePlace } from "@/router";
import { PageHeader, useMe } from "@/components/common";
import { attempt } from "@/components/toast";
import { Checkbox } from "@/components/ui/menus";
import { FieldRow, Input, NativeSelect, Textarea } from "@/components/ui/basics";
import { Button } from "@/components/ui/button";

interface Item { title: string; assignee: string | null; due: string | null; line: string; keep: boolean }

export function MeetingNotes() {
  const me = useMe();
  const name = useNames();
  const place = usePlace();
  const editable = me.projects.filter((p) => !p.own && !p.archived && (p.level === "edit" || p.level === "lead"));
  const asked = place.query.get("project");
  const [project, setProject] = useState(asked && editable.some((p) => p.key === asked) ? asked : editable[0]?.key || "");
  const [notes, setNotes] = useState("");
  const [items, setItems] = useState<Item[] | null>(null);
  const [people, setPeople] = useState<string[]>([]);
  const [sections, setSections] = useState<{ id: string; name: string }[]>([]);
  const [section, setSection] = useState("");
  const [busy, setBusy] = useState(false);
  const keep = (items || []).filter((i) => i.keep && i.title.trim());

  const readNotes = () => void attempt(async () => {
    setBusy(true);
    try {
      const r = await post<{ items: Omit<Item, "keep">[]; people: string[]; sections: { id: string; name: string }[] }>(`/projects/${project}/notes/read`, { notes });
      setItems(r.items.map((i) => ({ ...i, keep: true })));
      setPeople(r.people);
      setSections(r.sections);
      setSection(r.sections[0]?.id || "");
    } finally { setBusy(false); }
  });
  const make = () => void attempt(async () => {
    setBusy(true);
    try {
      await post(`/projects/${project}/notes`, { section: section || null, items: keep.map(({ title, assignee, due }) => ({ title, assignee, due })) });
      refresh();
      navigate("/p/" + project);
    } finally { setBusy(false); }
  }, `Added ${keep.length} task${keep.length === 1 ? "" : "s"}.`);
  const change = (n: number, c: Partial<Item>) => setItems((list) => (list || []).map((x, i) => (i === n ? { ...x, ...c } : x)));

  if (!editable.length) {
    return <div className="p-6 text-[13px] text-muted-foreground">You need to be able to change a project to add tasks to it.</div>;
  }
  return (
    <div className="flex min-h-full flex-col">
      <PageHeader title="Tasks from meeting notes" icon={<span className="flex size-9 items-center justify-center rounded-xl bg-muted"><NotebookPenIcon className="size-5 text-muted-foreground" /></span>}
        subtitle="Paste your notes. Docket finds the action items, with who and when, for you to check." />
      <div className="flex w-full max-w-3xl flex-col gap-4 px-4 py-5 md:px-6">
        {items === null ? (
          <>
            <FieldRow label="Add them to">
              <NativeSelect value={project} onChange={(e) => setProject(e.target.value)} className="max-w-sm">
                {editable.map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}
              </NativeSelect>
            </FieldRow>
            <FieldRow label="Meeting notes">
              <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={14} maxLength={30000} autoFocus
                placeholder={"Maya will send the revised bell schedule by Friday.\n- [ ] Book the auditorium (Luis) by 1/15\nAction: update the family handbook\n\nNext steps\n- Draft the field trip form by end of week"} />
            </FieldRow>
            <details className="text-[13px] text-muted-foreground">
              <summary className="cursor-pointer">What counts as an action item</summary>
              <ul className="mt-2 list-disc pl-5">
                <li>A checkbox: <code>[ ]</code> or <code>☐</code>. Ticked ones are left out.</li>
                <li>A line starting with Action, To do, Next step or Follow up.</li>
                <li>Anything under a heading like Action items or Next steps.</li>
                <li>“Maya will …” or “@maya …”, for someone on the project.</li>
              </ul>
              <p className="mt-2">Who: @name, “Name will”, “Name:” or “(Name)”. When: “by Friday”, “due 1/15”, “before Jan 30”, “by end of week”.</p>
            </details>
            <div><Button onClick={readNotes} disabled={busy || !notes.trim() || !project}><ListChecksIcon />Find action items</Button></div>
          </>
        ) : !items.length ? (
          <div className="flex flex-col items-start gap-3">
            <p className="text-[13px]">No action items found. Mark them with <code>[ ]</code>, start them with “Action:”, or put them under a heading such as “Next steps”.</p>
            <Button variant="outline" size="sm" onClick={() => setItems(null)}><ArrowLeftIcon />Back to the notes</Button>
          </div>
        ) : (
          <>
            <p className="text-[13px] text-muted-foreground">
              Found {items.length}. Untick any you don't want and fix anything Docket got wrong. They'll go into <Link to={"/p/" + project}>{editable.find((p) => p.key === project)?.name}</Link>, labelled <em>meeting</em>.
            </p>
            {sections.length > 0 && (
              <FieldRow label="Section" className="max-w-xs">
                <NativeSelect value={section} onChange={(e) => setSection(e.target.value)}>
                  {sections.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
                  <option value="">No section</option>
                </NativeSelect>
              </FieldRow>
            )}
            <ul className="flex flex-col gap-2">
              {items.map((i, n) => (
                <li key={n} className="flex gap-3 rounded-xl border bg-card p-3">
                  <Checkbox checked={i.keep} onCheckedChange={(v) => change(n, { keep: !!v })} aria-label={`Add “${i.title}”`} className="mt-2" />
                  <div className="flex min-w-0 flex-1 flex-col gap-2">
                    <Input value={i.title} maxLength={200} onChange={(e) => change(n, { title: e.target.value })} aria-label="Task title" disabled={!i.keep} />
                    <div className="flex flex-wrap gap-2">
                      <NativeSelect value={i.assignee || ""} onChange={(e) => change(n, { assignee: e.target.value || null })} aria-label="Assignee" className="w-48" disabled={!i.keep}>
                        <option value="">No one yet</option>
                        {people.map((a) => <option key={a} value={a}>{name(a).name}</option>)}
                      </NativeSelect>
                      <Input type="date" value={i.due || ""} onChange={(e) => change(n, { due: e.target.value || null })} aria-label="Due date" className="w-40" disabled={!i.keep} />
                    </div>
                    <p className="truncate text-xs text-muted-foreground" title={i.line}>From: {i.line}</p>
                  </div>
                </li>
              ))}
            </ul>
            <div className="flex flex-wrap gap-2">
              <Button onClick={make} disabled={busy || !keep.length}>Add {keep.length} task{keep.length === 1 ? "" : "s"}</Button>
              <Button variant="ghost" onClick={() => setItems(null)}><ArrowLeftIcon />Back to the notes</Button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
