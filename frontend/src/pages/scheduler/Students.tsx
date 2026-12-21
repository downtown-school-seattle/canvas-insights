import { useEffect, useRef, useState } from "react";
import { Button, Check, Labelled, Notice, NumberInput, Select, Sheet, Tag, TextInput, plural } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { PanelSection, SidePanel, WithPanel, usePanel } from "../../ui/panel";
import { SaveBar } from "../../ui/savebar";
import { DataTable, Hl } from "../../ui/table";
import { useDraft, useStored, useUnsavedGuard } from "../../lib/state";
import { toast } from "../../ui/toast";
import { BlockPicks, Locked, RequestsEditor, useSaveParts } from "./common";
import { useSched, type Request, type Student } from "./data";

const SOURCES: Record<string, string> = { plan: "4-year plan", import: "File", manual: "Added here" };
const blank = (): Student => ({ id: "", name: "", first_name: "", last_name: "", email: "", host_id: "", grade: 9, source: "manual", incoming: true, requests: [], unavailable: [], note: "" });

export function Students() {
  const { D, send, names, locked } = useSched();
  const [panel, open, close] = usePanel();
  const [grade, setGrade] = useStored("sched-st-grade", "");
  const [show, setShow] = useStored("sched-st-show", "");
  const [busy, setBusy] = useState("");
  const [result, setResult] = useState<{ message: string; unknown?: { course: string; students: number }[]; columns?: Record<string, string> } | null>(null);
  const [err, setErr] = useState("");
  const [kind, setKind] = useState("incoming");
  const file = useRef<HTMLInputElement>(null);
  const confirm = useConfirm();
  const id = panel?.startsWith("student:") ? panel.slice(8) : null;

  const act = async (path: string, label: string, body: Record<string, unknown> = {}) => {
    setBusy(label); setErr(""); setResult(null);
    try { const out = await send<any>(path, body); setResult(out); toast(out.message || "Done."); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };
  const rows = D.students.filter((s) => (!grade || String(s.grade) === grade)
    && (!show || (show === "none" ? !s.requests.length : show === "incoming" ? s.incoming : s.source === show)))
    .sort((a, b) => b.grade - a.grade || a.name.localeCompare(b.name));
  const at = id ? rows.findIndex((s) => s.id === id) : -1;

  return (
    <WithPanel panel={id ? <StudentPanel key={id} id={id} onClose={close} onAdded={(sid) => open("student:" + sid)}
      onPrev={at > 0 ? () => open("student:" + rows[at - 1].id) : undefined}
      onNext={at >= 0 && at < rows.length - 1 ? () => open("student:" + rows[at + 1].id) : undefined} /> : null}>
      <Locked>
        <Sheet title="Bring students in" hint="From approved 4-year plans (requests come with them), from a file exported from the school's information system (incoming students who aren't in Canvas yet, or requests made there), or one at a time.">
          <div className="u-stack">
            <div className="u-row">
              <Button variant="primary" busy={busy === "plans" && "Reading plans…"} onClick={() => act("/api/scheduler/students/from-plans", "plans")}>Bring in 4-year plans for {D.year}</Button>
              <Button onClick={() => open("student:new")}>Add a student</Button>
              {D.setup.templates.length ? <Button busy={busy === "tpl" && "Filling in…"} onClick={() => act("/api/scheduler/students/templates", "tpl")}>Give students with no requests their grade's usual courses</Button> : null}
              {D.blackbaud ? <Button busy={busy === "bb" && "Reading Blackbaud…"} title="Teachers' emails and courses' Blackbaud codes from this year's Blackbaud classes, and students' IDs from Canvas. Only empty fields are filled." onClick={() => act("/api/scheduler/from-blackbaud", "bb")}>Fill in IDs and codes from Blackbaud</Button> : null}
            </div>
            <div className="u-row">
              <span className="u-small">Import a CSV file:</span>
              <Select auto value={kind} onChange={setKind} aria-label="What the file holds" options={[["incoming", "Incoming students (a list of students)"], ["students", "Current students (a list of students)"], ["requests", "Course requests (a row per request)"]]} />
              <input ref={file} type="file" accept=".csv,.txt,text/csv" aria-label="CSV file" onChange={async () => {
                const f = file.current?.files?.[0];
                if (!f) return;
                await act("/api/scheduler/students/import", "file", { csv: await f.text(), incoming: kind === "incoming" });
                if (file.current) file.current.value = "";
              }} />
              {busy === "file" ? <span className="u-busy-dot" aria-label="Reading the file" /> : null}
            </div>
            <p className="u-hint">Columns are found by name: an ID (host ID, student ID), first and last name or name, email, grade, and for requests the course code or name, with alternate and priority columns if the file has them.</p>
            {err ? <Notice tone="error">{err}</Notice> : null}
            {result ? <Notice tone={result.unknown?.length ? "warn" : "ok"}>
              <div>{result.message}{result.columns ? ` Columns used: ${Object.values(result.columns).join(", ")}.` : ""}
                {result.unknown?.length ? <div>Not matched to a course (add the course, or its code in the information system, on Courses): {result.unknown.map((u) => `${u.course} (${u.students})`).join(", ")}</div> : null}</div>
            </Notice> : null}
          </div>
        </Sheet>
      </Locked>

      <Sheet flush title="Students and their requests">
        <DataTable id="sched-students" rows={rows} rowKey={(s) => s.id} selected={id} onOpen={(s) => open("student:" + s.id)}
          findText={(s) => `${s.name} ${s.host_id || ""} ${s.email || ""}`} findLabel="Find a student" noun={["student", "students"]}
          empty="No students yet. Bring in 4-year plans, import a file, or add one."
          tools={<>
            <Select auto value={grade} onChange={setGrade} aria-label="Grade" options={[["", "Every grade"], ...[9, 10, 11, 12].map((g) => [String(g), `Grade ${g}`] as [string, string])]} />
            <Select auto value={show} onChange={setShow} aria-label="Show" options={[["", "Everyone"], ["none", "No requests yet"], ["incoming", "Incoming"], ["plan", "From 4-year plans"], ["import", "From a file"], ["manual", "Added here"]]} />
          </>}
          columns={[
            { key: "n", label: "Student", rowHeader: true, sort: (s) => s.name, render: (s) => <Hl>{s.name}</Hl> },
            { key: "g", label: "Grade", num: true, sort: (s) => s.grade, render: (s) => s.grade || "" },
            { key: "f", label: "From", sort: (s) => s.source, render: (s) => <span className="u-row" style={{ gap: 4 }}><Tag>{SOURCES[s.source] || s.source}</Tag>{s.incoming ? <Tag tone="ink">Incoming</Tag> : null}</span> },
            { key: "r", label: "Requests", sort: (s) => s.requests.length, render: (s) => s.requests.length ? (
              <span className="u-small">{s.requests.map((r, i) => <span key={r.course}>{i ? ", " : ""}<span className={r.required ? "" : "u-muted"}>{names.code(r.course)}</span>{r.alternates.length ? <span className="u-muted"> (or {r.alternates.map(names.code).join(", ")})</span> : null}</span>)}</span>
            ) : <Tag tone="amber">None yet</Tag> },
          ]} />
      </Sheet>

      <Templates />

      {D.students.length && !locked ? (
        <div className="u-row end">
          <Button variant="danger" size="small" onClick={async () => {
            if (!(await confirm({ title: `Remove all ${D.students.length} students?`, body: `Their requests for ${D.year} go too. 4-year plans aren't touched, and the setup is kept as a version first.`, yes: "Remove every student", danger: true }))) return;
            act("/api/scheduler/students/delete", "del", { all: true });
          }}>Remove every student</Button>
        </div>
      ) : null}
    </WithPanel>
  );
}

function Templates() {
  const { D } = useSched();
  const t = useDraft(D.setup.templates);
  const s = useSaveParts();
  useUnsavedGuard(t.dirty);
  return (
    <details className="u-sheet sc-details">
      <summary className="u-sheet-h">Each grade's usual courses</summary>
      <div className="u-sheet-body u-stack">
        <p className="u-muted u-small">For incoming students who haven't made requests yet: the courses most students in their grade take.</p>
        <Locked>
          {[9, 10, 11, 12].map((g) => {
            const cur = t.draft.find((x) => x.grade === g);
            return (
              <div key={g} className="sc-tpl"><strong>Grade {g}</strong>
                <RequestsEditor value={cur ? cur.requests : []} onChange={(v: Request[]) => t.update((d) => { const x = d.find((y) => y.grade === g); if (x) x.requests = v; else d.push({ grade: g, requests: v }); })} />
              </div>
            );
          })}
        </Locked>
        <SaveBar dirty={t.dirty} saving={s.saving} error={s.error} what="changes to the usual courses" onSave={() => s.save({ templates: t.draft })} onDiscard={t.reset} />
      </div>
    </details>
  );
}

function StudentPanel({ id, onClose, onAdded, onPrev, onNext }: { id: string; onClose: () => void; onAdded: (id: string) => void; onPrev?: () => void; onNext?: () => void }) {
  const { D, send, names } = useSched();
  const isNew = id === "new";
  const source = isNew ? blank() : D.students.find((s) => s.id === id);
  const ed = useDraft<Student>(source || blank());
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const confirm = useConfirm();
  useUnsavedGuard(ed.dirty);
  useEffect(() => { setError(""); }, [id]);
  if (!source) return <SidePanel title="Not here any more" onClose={onClose}><p>That student was removed from this year's schedule.</p></SidePanel>;
  const s = ed.draft;
  const set = (fn: (x: Student) => void) => ed.update(fn);
  const save = async () => {
    setSaving(true); setError("");
    try {
      const out = await send<any>("/api/scheduler/students", { student: s });
      toast(`Saved ${s.name || "the student"}.`);
      if (isNew) {
        const made = (out.students as Student[] | undefined)?.find((x) => x.name === s.name);
        if (made) onAdded(made.id); else onClose();
      }
    } catch (e) { setError((e as Error).message); } finally { setSaving(false); }
  };
  const remove = async () => {
    if (!(await confirm({ title: `Remove ${s.name}?`, body: `They come out of ${D.year}'s schedule, with their requests.`, yes: "Remove", danger: true }))) return;
    try { await send("/api/scheduler/students/delete", { ids: [s.id] }); toast(`Removed ${s.name}.`); onClose(); }
    catch (e) { setError((e as Error).message); }
  };
  return (
    <SidePanel kicker={isNew ? "New student" : `Grade ${s.grade || "?"}${s.incoming ? ", incoming" : ""}`} title={s.name || "New student"} onClose={onClose}
      onPrev={ed.dirty ? undefined : onPrev} onNext={ed.dirty ? undefined : onNext}
      foot={<>
        <SaveBar dirty={ed.dirty || isNew} saving={saving} error={error} onSave={save} onDiscard={isNew ? onClose : ed.reset} label={isNew ? "Add" : "Save"} />
        {!ed.dirty && !isNew ? <Button variant="danger" size="small" onClick={remove}>Remove</Button> : null}
      </>}>
      {s.source === "plan" ? <Notice>From their 4-year plan: bringing plans in again replaces these requests.</Notice> : null}
      <Locked>
        <PanelSection title="Requests, most important first">
          <RequestsEditor value={s.requests} onChange={(v) => set((x) => { x.requests = v; })} />
          <p className="u-hint">Required: a course they need (English, a sequence). Alternates are taken, in order, if the first choice can't fit.</p>
        </PanelSection>
        <PanelSection title="About them">
          <div className="u-form-grid">
            <Labelled label="Name">{(i) => <TextInput id={i} value={s.name} onChange={(v) => set((x) => { x.name = v; })} />}</Labelled>
            <Labelled label="Grade next year">{(i) => <NumberInput id={i} min={0} max={13} value={s.grade || ""} onChange={(v) => set((x) => { x.grade = v === "" ? 0 : v; })} />}</Labelled>
            <Labelled label="First name">{(i) => <TextInput id={i} value={s.first_name} onChange={(v) => set((x) => { x.first_name = v; })} />}</Labelled>
            <Labelled label="Last name">{(i) => <TextInput id={i} value={s.last_name} onChange={(v) => set((x) => { x.last_name = v; })} />}</Labelled>
            <Labelled label="ID in the information system" hint="For the exports">{(i) => <TextInput id={i} value={s.host_id} onChange={(v) => set((x) => { x.host_id = v; })} />}</Labelled>
            <Labelled label="Email">{(i) => <TextInput id={i} type="email" value={s.email} onChange={(v) => set((x) => { x.email = v; })} />}</Labelled>
            <div className="wide"><Check checked={s.incoming} onChange={(v) => set((x) => { x.incoming = v; })}>New to the school next year</Check></div>
            <div className="wide u-field"><span className="u-label">Can't be in class during</span><BlockPicks chosen={s.unavailable} label="Not available" onChange={(v) => set((x) => { x.unavailable = v; })} /><span className="u-hint">An internship, a class elsewhere, a late start</span></div>
            <Labelled label="Note" wide>{(i) => <TextInput id={i} value={s.note} onChange={(v) => set((x) => { x.note = v; })} />}</Labelled>
          </div>
        </PanelSection>
      </Locked>
      {!isNew && D.runs.length ? <p className="u-fine">Their schedule in a build: open the build and choose Students. {plural(s.requests.length, "request")}; codes {s.requests.map((r) => names.code(r.course)).join(", ")}.</p> : null}
    </SidePanel>
  );
}
