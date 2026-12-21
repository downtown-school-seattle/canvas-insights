// Questionnaires for counselors: the list, building one, and reading the
// answers.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "../../lib/api";
import { useStored, useUnsavedGuard } from "../../lib/state";
import { shortDate } from "../../lib/time";
import { Button, Check, Labelled, Loading, Notice, PageHead, SearchBox, Select, Sheet, Tag, TextArea, TextInput, plural } from "../../ui/basics";
import { Down, Up } from "../../ui/icons";
import { useConfirm } from "../../ui/overlay";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import { day } from "../requests/util";
import { Answers, LIST, copy, download, gradeYears, on, yearLabel, type Q } from "./shared";

const STATE: Record<string, [string, "green" | "amber" | undefined]> = { open: ["Open", "green"], draft: ["Draft", "amber"], closed: ["Closed", undefined] };

export function Questionnaires({ base }: { base: any }) {
  const nav = useNavigate();
  const order: Record<string, number> = { open: 0, draft: 1, closed: 2 };
  const qs = (base.questionnaires || []).slice().sort((a: any, b: any) => order[a.status] - order[b.status] || (b.created_at || "").localeCompare(a.created_at || ""));
  return (
    <div className="u-stack">
      <Sheet flush title="Your questionnaires">
        <DataTable id="cc-forms" rows={qs} rowKey={(q: any) => q.id} onOpen={(q: any) => nav(`/counseling/form/${q.id}/responses`)} noun={["questionnaire", "questionnaires"]}
          empty="None yet. Start one from scratch or from one of the starting points." findText={(q: any) => q.title} findLabel="Find a questionnaire"
          columns={[
            { key: "t", label: "Questionnaire", rowHeader: true, sort: (q: any) => q.title, render: (q: any) => <><Link to={`/counseling/form/${q.id}/responses`} onClick={(e) => e.stopPropagation()}><Hl>{q.title}</Hl></Link>
              <span className="u-fine" style={{ display: "block" }}>{q.class_of.length ? q.class_of.map((y: number) => `Class of ${y}`).join(", ") : "Every class year"}{q.due ? `, due ${day(q.due)}` : ""}</span></> },
            { key: "s", label: "Status", sort: (q: any) => order[q.status], render: (q: any) => <Tag tone={STATE[q.status][1]}>{STATE[q.status][0]}</Tag> },
            { key: "e", label: "", render: (q: any) => <Button variant="quiet" size="small" onClick={(e) => { e.stopPropagation(); nav(`/counseling/form/${q.id}/edit`); }}>Edit</Button> },
          ]} />
      </Sheet>
      <Sheet title="Starting points" hint="From the forms the office used before. Copy one, change anything, then open it for a class year.">
        <ul className="cc-starts">{base.templates.map((t: any) => (
          <li key={t.key}><span><strong>{t.title}</strong> <span className="u-muted u-small">{plural(t.questions.length, "question")}</span></span>
            <Button size="small" onClick={() => nav(`/counseling/form/new/${t.key}`)}>Use this</Button></li>
        ))}</ul>
      </Sheet>
    </div>
  );
}

export function Builder({ base, id, template }: { base: any; id?: string; template?: string }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const confirm = useConfirm();
  const existing = id ? (base.questionnaires || []).find((q: any) => q.id === id) : null;
  const t = template ? base.templates.find((x: any) => x.key === template) : null;
  const [d, setD] = useState(() => {
    const src = existing || t || { title: "", intro: "", questions: [{ id: "", type: "long", label: "", help: "", required: true }] };
    return { id: existing?.id || "", title: src.title, intro: src.intro || "", due: existing?.due || "", status: existing?.status || "draft",
      class_of: existing ? existing.class_of.slice() : [base.senior_class], questions: JSON.parse(JSON.stringify(src.questions)) as Q[],
      share_with_letters: existing ? !!existing.share_with_letters : t?.key === "activities" };
  });
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  useUnsavedGuard(dirty && !busy);
  if (id && !existing) return <Notice tone="error">That questionnaire isn't here any more.</Notice>;
  const set = (patch: Partial<typeof d>) => { setD({ ...d, ...patch }); setDirty(true); };
  const setQ = (i: number, patch: Partial<Q>) => set({ questions: d.questions.map((q, n) => (n === i ? { ...q, ...patch } : q)) });
  const move = (i: number, by: number) => { const j = i + by; if (j < 0 || j >= d.questions.length) return; const qs = d.questions.slice(); [qs[i], qs[j]] = [qs[j], qs[i]]; set({ questions: qs }); };
  const save = async () => {
    setBusy(true);
    try {
      const out = await api<any>("/api/counseling/questionnaires", d);
      qc.setQueryData([LIST], (b: any) => (b ? { ...b, questionnaires: out.questionnaires } : b));
      setDirty(false);
      toast(`Saved.${d.status === "open" ? ` Students in ${d.class_of.length ? d.class_of.map((y: number) => `the class of ${y}`).join(" and ") : "every class year"} can answer it now.` : ""}`);
      nav("/counseling/forms");
    } catch (e) { toast((e as Error).message, { kind: "error" }); setBusy(false); }
  };
  return (
    <div className="u-stack cc-builder">
      <p className="cc-back"><Link to="/counseling/forms">← Questionnaires</Link></p>
      <Sheet>
        <div className="u-stack">
          <Labelled label="Title" wide>{(i) => <TextInput id={i} value={d.title} maxLength={200} onChange={(v) => set({ title: v })} />}</Labelled>
          <Labelled label="Introduction" hint="Shown above the questions." wide>{(i) => <TextArea id={i} rows={4} maxLength={4000} value={d.intro} onChange={(v) => set({ intro: v })} />}</Labelled>
          <div className="u-form-grid">
            <Labelled label="Due">{(i) => <TextInput id={i} type="date" value={d.due} onChange={(v) => set({ due: v })} />}</Labelled>
            <Labelled label="Status">{(i) => <Select id={i} value={d.status} onChange={(v) => set({ status: v })} options={[["draft", "Draft: students don't see it"], ["open", "Open: students can answer"], ["closed", "Closed: answers kept, no changes"]]} />}</Labelled>
          </div>
          <fieldset className="cc-fieldset"><legend className="u-label">Who answers</legend>
            <div className="u-row">{gradeYears(base).map((y) => <Check key={y} checked={d.class_of.includes(y)} onChange={(v) => set({ class_of: gradeYears(base).filter((x) => (x === y ? v : d.class_of.includes(x))) })}>{yearLabel(base, y)}</Check>)}</div>
            <p className="u-hint">Leave all unticked for every class year.</p></fieldset>
          {on(base, "letters") ? <Check checked={d.share_with_letters} onChange={(v) => set({ share_with_letters: v })}>Teachers a student asks for a letter see that student's answers (once sent)</Check> : null}
        </div>
      </Sheet>
      <Sheet title="Questions">
        <ol className="cc-bq-list">
          {d.questions.map((q, i) => (
            <li key={i} className="cc-bq">
              <div className="cc-bq-head">
                <span className="cc-bq-n">{i + 1}</span>
                <Select auto aria-label="Kind of question" value={q.type} onChange={(v) => setQ(i, { type: v, options: (v === "choice" || v === "multi") && !q.options ? ["", ""] : q.options })}
                  options={Object.entries(base.types as Record<string, string>).map(([k, v]) => [k, v] as [string, string])} />
                <Check checked={!!q.required} onChange={(v) => setQ(i, { required: v })}>Required</Check>
                <span className="u-grow" />
                <Button variant="quiet" size="small" aria-label="Move up" disabled={!i} onClick={() => move(i, -1)}><Up /></Button>
                <Button variant="quiet" size="small" aria-label="Move down" disabled={i === d.questions.length - 1} onClick={() => move(i, 1)}><Down /></Button>
                <Button variant="quiet" size="small" onClick={() => set({ questions: d.questions.filter((_, n) => n !== i) })}>Remove</Button>
              </div>
              <TextArea rows={2} maxLength={500} aria-label="Question" placeholder="The question" value={q.label} onChange={(v) => setQ(i, { label: v })} />
              <TextInput maxLength={1000} placeholder="Help text (optional)" aria-label="Help text" value={q.help || ""} onChange={(v) => setQ(i, { help: v })} />
              {q.type === "choice" || q.type === "multi" ? <Labelled label="Choices, one per line">{(id) => <TextArea id={id} rows={3} placeholder="One choice per line"
                value={(q.options || []).join("\n")} onChange={(v) => setQ(i, { options: v.split("\n") })} onBlur={() => setQ(i, { options: (q.options || []).map((x) => x.trim()).filter(Boolean) })} />}</Labelled> : null}
            </li>
          ))}
        </ol>
        <Button onClick={() => set({ questions: [...d.questions, { id: "", type: "long", label: "", help: "", required: true }] })}>Add a question</Button>
      </Sheet>
      <div className="cc-foot">
        {existing ? <Button variant="danger" onClick={async () => {
          if (!(await confirm({ title: `Delete “${existing.title}”?`, body: "And every student's answers to it. This can't be undone.", yes: "Delete it", no: "Keep it", danger: true }))) return;
          try { const out = await api<any>(`/api/counseling/questionnaires/${existing.id}/delete`, {}); qc.setQueryData([LIST], (b: any) => ({ ...b, questionnaires: out.questionnaires })); setDirty(false); toast("Deleted."); nav("/counseling/forms"); }
          catch (e) { toast((e as Error).message, { kind: "error" }); }
        }}>Delete questionnaire…</Button> : null}
        <span className="u-grow" />
        <Button variant="quiet" onClick={() => nav("/counseling/forms")}>Cancel</Button>
        <Button variant="primary" busy={busy && "Saving…"} onClick={save}>Save</Button>
      </div>
    </div>
  );
}

export function Responses({ base, id }: { base: any; id: string }) {
  const q = useQuery<any>({ queryKey: [`/api/counseling/questionnaires/${encodeURIComponent(id)}/responses`] });
  const [search, setSearch] = useStored("cc-resp-q", "");
  if (q.isPending) return <Loading label="Loading answers…" />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const d = q.data;
  const f = d.questionnaire;
  const emails = d.waiting.map((w: any) => w.email).filter(Boolean);
  const t = search.trim().toLowerCase();
  const rows = d.responses.filter((r: any) => !t || `${r.name} ${JSON.stringify(r.answers)}`.toLowerCase().includes(t));
  const sums = f.questions.filter((x: Q) => d.summary[x.id]);
  void base;
  return (
    <>
      <PageHead kicker={`${plural(d.responses.length, "response")}, ${plural(d.waiting.length, "student")} still to answer`} title={f.title}
        actions={<Link className="u-btn" to={`/counseling/form/${f.id}/edit`}>Edit</Link>} />
      <p className="cc-back"><Link to="/counseling/forms">← Questionnaires</Link></p>
      <div className="u-stack">
        <Sheet title="Not done yet">
          <div className="u-stack">
            {d.waiting.length ? <p className="u-small">{d.waiting.map((w: any) => w.name + (w.started ? " (started)" : "")).join(", ")}</p> : <p className="u-muted">Everyone has answered.</p>}
            <div className="u-row">
              <Button disabled={!emails.length} onClick={() => copy(emails.join(", "), plural(emails.length, "email"))}>Copy {plural(emails.length, "email")}</Button>
              <Button disabled={!d.responses.length} onClick={() => download(`${f.title.replace(/[^\w-]+/g, "_")}.csv`, [["Student", "Class of", "Sent", ...f.questions.map((x: Q) => x.label)],
                ...d.responses.map((r: any) => [r.name, r.class_of, r.submitted_at, ...f.questions.map((x: Q) => { const v = r.answers[x.id]; return Array.isArray(v) ? v.join("; ") : v || ""; })])])}>Download CSV</Button>
            </div>
          </div>
        </Sheet>
        {sums.length ? (
          <Sheet title="At a glance">
            <div className="cc-sums">{sums.map((x: Q) => {
              const counts = d.summary[x.id] as Record<string, number>;
              const total = Object.values(counts).reduce((a, b) => a + b, 0) || 1;
              const top = Math.max(...Object.values(counts), 1);
              return (
                <div key={x.id} className="cc-sum">
                  <p className="cc-q-label">{x.label}</p>
                  <ul>{Object.entries(counts).map(([k, n]) => (
                    <li key={k}><span className="cc-sum-k">{k}</span>
                      <span className="cc-sum-bar" role="img" aria-label={`${n} of ${total}`}><span style={{ width: `${(100 * n) / top}%` }} /></span>
                      <span className="cc-sum-n">{n}</span></li>
                  ))}</ul>
                </div>
              );
            })}</div>
          </Sheet>
        ) : null}
        <Sheet flush title="Answers">
          <div className="u-table-tools"><SearchBox value={search} onChange={setSearch} label="Search answers" /><span className="u-table-count">{plural(rows.length, "response")}</span></div>
          {rows.length ? rows.map((r: any) => (
            <details key={r.student_id ?? r.name} className="cc-resp"><summary><strong>{r.name}</strong> <span className="u-muted u-small">sent {shortDate(r.submitted_at)}</span></summary>
              <Answers questions={f.questions} answers={r.answers} /></details>
          )) : <p className="u-empty">{d.responses.length ? "Nothing matches." : "No answers yet."}</p>}
        </Sheet>
      </div>
    </>
  );
}
