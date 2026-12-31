// New students from Ravenna: admitted students who are coming, compared with
// Blackbaud, and the Blackbaud import files for the new ones. Reads only;
// see insights/admits.py for what's read from Ravenna and what never is.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { appName } from "../../lib/boot";
import { remember } from "../../shell/Find";
import { Link } from "react-router";
import { Button, ButtonLink, Empty, Figure, Figures, Labelled, Loading, Notice, PageHead, Select, Sheet, Switch, Tag, TextInput, plural } from "../../ui/basics";
import { Segmented } from "../../ui/pick";
import { FieldGroup, Full } from "../../ui/fieldgroup";
import { Review, Steps, useStep } from "../../ui/steps";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import { useConfirm } from "../../ui/overlay";
import "./admits.css";

const KEY = ["/api/admits"];
const when = (s: string) => new Date(s).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
// What each Blackbaud import file holds, in the order Blackbaud needs them (insights/admits.py FILES).
const HOLDS: Record<string, string> = {
  candidates: "Each student: Blackbaud ID, name, gender, birthday.",
  parents: "Each new parent: name, address, phones, email, work. Parents already in Blackbaud are left out.",
  relationships: "Who is whose parent, and who the student lives with.",
  spouses: "Two parents in one household. Same columns as Relationships, so the same import works.",
  roles: "The year, level and grade they enroll in, and the checklist.",
  decisions: "The school's decision and its date.",
  schools: "The school each student comes from.",
};
const TONE: Record<string, "mark" | "green" | "amber" | "red"> = { new: "mark", in_blackbaud: "green", check: "amber", withdrew: "red" };

export default function Admits() {
  const qc = useQueryClient();
  const q = useQuery<any>({ queryKey: KEY });
  const [busy, setBusy] = useState(false);
  const [which, setWhich] = useState<string>("new");
  const [show, setShow] = useState("all");
  useEffect(() => { document.title = `New students from Ravenna · ${appName()}`; remember("New students from Ravenna"); }, []);
  if (q.isPending) return <><PageHead kicker="Records" title="New students from Ravenna" /><Loading /></>;
  if (q.error) return <><PageHead kicker="Records" title="New students from Ravenna" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  const last = d.last;
  const rows: any[] = last?.rows || [];
  const run = async () => {
    setBusy(true);
    try { qc.setQueryData(KEY, await api<any>("/api/admits", { check: true })); toast("Checked."); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(false); }
  };
  const qs = which === "all" ? "?which=all" : "";
  return (
    <div className="ad-page">
      <PageHead kicker="Records" title="New students from Ravenna" actions={<Button variant="primary" busy={busy} disabled={!d.connected} onClick={run}>{last ? "Check again" : "Check now"}</Button>} />
      <div className="u-stack">
        {!d.connected ? <Notice>{d.admin ? "Paste a Ravenna API key in Setup, below, to start." : "An Insights admin needs to add a Ravenna API key first."}</Notice> : null}
        {last ? <Sheet title={`Checked ${when(last.at)}${last.by ? ` by ${last.by}` : ""}`}
          hint="Students Ravenna says are enrolling, against Blackbaud's students and this year's candidates. The accounts job checks each night and tells you when someone new is ready.">
          <Figures>{Object.entries(d.status).map(([k, label]) => <Figure key={k} value={last.counts[k] || 0} label={label as string} hot={k === "new" && !!last.counts[k]} />)}</Figures>
        </Sheet> : null}
        {last && rows.length ? <Sheet flush title="Students">
          <DataTable id="ad" rows={rows.filter((r) => show === "all" || r.status === show)} rowKey={(r: any) => r.ravenna_id} findText={(r: any) => r.name} findLabel="Find a student"
            noun={["student", "students"]} empty="No one matches."
            tools={<Segmented label="Show" small value={show} onChange={setShow} options={[["all", "All"], ...Object.entries(d.status).map(([k, l]) => [k, l as string] as [string, string])]} />}
            columns={[
              { key: "name", label: "Student", rowHeader: true, sort: (r: any) => r.name, render: (r: any) => <Hl>{r.name}</Hl> },
              { key: "grade", label: "Grade", sort: (r: any) => r.grade, render: (r: any) => r.grade },
              { key: "host_id", label: "Blackbaud ID", sort: (r: any) => r.host_id, render: (r: any) => <span className="u-small">{r.host_id || (r.status === "new" ? "No ID yet (needs their grade)" : "")}{r.blackbaud ? ` (Blackbaud has ${r.blackbaud})` : ""}</span> },
              { key: "status", label: "", srLabel: "Found", sort: (r: any) => r.status, render: (r: any) => <Tag tone={TONE[r.status]}>{d.status[r.status]}</Tag> },
            ]} />
        </Sheet> : last ? <Empty title="No one enrolling yet">Ravenna lists no students who are enrolling.</Empty> : null}
        {last && d.admin && d.config.direct && last.counts.new ? <Direct rows={rows} onDone={(o) => qc.setQueryData(KEY, o)} /> : null}
        {last && Object.keys(d.progress || {}).length ? <Journey d={d} rows={rows} onDone={(o) => qc.setQueryData(KEY, o)} /> : null}
        {last ? <Sheet title="Blackbaud import files"
          hint="Made from Ravenna when you download them and never kept. Import them in Blackbaud (Core → Import) in the order listed: each one needs the ones before it.">
          <Steps id="import" label="Make Blackbaud import files"
            steps={[
              { key: "who", title: "Who goes in the files", body: <div className="u-stack">
                <Segmented label="Students" value={which} onChange={setWhich} options={[["new", `Not in Blackbaud yet (${last.counts.new || 0})`], ["all", "Everyone enrolling"]]} />
                <p className="u-small">{(which === "all" ? rows.filter((r) => r.status !== "withdrew") : rows.filter((r) => r.status === "new")).map((r) => r.name).join(", ") || "No one."}</p>
              </div> },
              { key: "files", title: "Download and import, in order", body: <div className="u-stack">
                <ol className="ad-files">{Object.entries(d.files).map(([k, label]) => <li key={k}><div className="ad-file">
                  <span><strong>{label as string}</strong><span className="u-small u-muted u-line">{HOLDS[k] || ""}</span></span>
                  <ButtonLink size="small" href={`/api/admits/files/${k}${qs}`}>Download</ButtonLink>
                </div></li>)}</ol>
                <Review items={[[which === "all" ? "Everyone enrolling" : "Students not in Blackbaud yet", which === "all" ? rows.filter((r) => r.status !== "withdrew").length : last.counts.new || 0]]}
                  note="Parents already in Blackbaud (a brother's or sister's) aren't added again; their relationships use the IDs they have. Check each file in Blackbaud's import preview before you accept it." />
              </div> },
            ]}
            finish={<ButtonLink variant="primary" href={`/api/admits/files/all${qs}`}>Download them all</ButtonLink>} />
        </Sheet> : null}
        {last && d.can_start_checklists ? <Joining d={d} rows={rows} onDone={(o) => qc.setQueryData(KEY, o)} /> : null}
        <Setup d={d} onSaved={(o) => qc.setQueryData(KEY, o)} />
      </div>
    </div>
  );
}

// Adding new students to Blackbaud directly (off unless an admin turns it on in Setup): a preview, then as you.
function Direct({ rows, onDone }: { rows: any[]; onDone: (o: any) => void }) {
  const confirm = useConfirm();
  const fresh = rows.filter((r) => r.status === "new" && r.host_id);
  const [prev, setPrev] = useState<any>(null);
  const [busy, setBusy] = useState("");
  const ids = fresh.map((r) => r.ravenna_id);
  const preview = async () => {
    setBusy("preview");
    try { setPrev(await api<any>(`/api/admits/blackbaud?ids=${ids.join(",")}`)); } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  const signIn = async () => {
    try { const o = await api<any>("/api/blackbaud/link", { purpose: "me" }); window.open(o.url, "_blank", "noopener"); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
  };
  const add = async () => {
    if (!(await confirm({ title: `Add ${plural(prev.students.length, "student")} to Blackbaud?`, body: `${prev.students.join(", ")}, ${plural(prev.parents_new, "new parent")} and ${plural(prev.relationships + prev.spouses, "relationship")}, made in Blackbaud as you. Anything already made is never made again.`, yes: "Add them", no: "Not now" }))) return;
    setBusy("add");
    try {
      const o = await api<any>("/api/admits/blackbaud", { ids, confirm: true });
      onDone(o);
      const bad = (o.results || []).filter((x: any) => !x.ok);
      toast(bad.length ? `Added what could be added; ${bad.map((x: any) => `${x.what}: ${x.message}`).join("; ")}` : "Added. Import the remaining files for roles, decisions and addresses.", { kind: bad.length ? "error" : undefined });
      setPrev(null);
    } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  return (
    <Sheet tone="ask" title="Add to Blackbaud directly" hint="Instead of importing the candidates, parents, relationships and spouses files. Made with your own Blackbaud sign-in.">
      {!prev ? <Button busy={busy === "preview"} onClick={preview}>Preview {plural(fresh.length, "new student")}</Button> : <div className="u-stack">
        <Review items={[["Students", prev.students.length], ["New parents", prev.parents_new], ["Relationships", prev.relationships], ["Spouses", prev.spouses]]}
          note={`Still from the files: ${prev.files_left.join(", ")}.`} />
        {prev.me ? <p><Button variant="primary" busy={busy === "add"} onClick={add}>Add {plural(prev.students.length, "student")} to Blackbaud</Button></p>
          : <p><Button onClick={signIn}>Sign in to Blackbaud</Button> <span className="u-small u-muted">then preview again.</span></p>}
      </div>}
    </Sheet>
  );
}

// Each coming student's way in, one row each, read from the parts of Insights that do each step
// (insights/admits.py progress): Blackbaud ID, Blackbaud, Google, Canvas, classes, advisor, checklist.
const STAGES: [string, string][] = [["id", "ID"], ["blackbaud", "Blackbaud"], ["google", "Google"], ["canvas", "Canvas"],
  ["classes", "Classes"], ["advisor", "Advisor"], ["checklist", "Checklist"]];

function Stage({ v }: { v?: [string, string] }) {
  if (!v) return null;
  const [state, text] = v;
  if (state === "done") return <Tag tone="green">{text || "Done"}</Tag>;
  if (state === "ready") return <Tag tone="mark">{text}</Tag>;
  return <span className="u-small u-muted">{state === "off" ? "—" : text || "Waiting"}</span>;
}

function Journey({ d, rows, onDone }: { d: any; rows: any[]; onDone: (o: any) => void }) {
  const confirm = useConfirm();
  const [busy, setBusy] = useState("");
  const coming = rows.filter((r) => d.progress[r.ravenna_id]);
  const need: string[] = d.canvas_needed || [];
  const names = coming.filter((r) => need.includes(r.ravenna_id)).map((r) => r.name);
  const canvas = async (action: "check" | "make") => {
    if (action === "make" && !(await confirm({ title: `Make ${plural(need.length, "Canvas account")}?`,
      body: `${names.join(", ")}. Each gets their school email as login and their Blackbaud ID as SIS ID, made in Canvas as you.`, yes: "Make them", no: "Not now" }))) return;
    setBusy(action);
    try {
      const o = await api<any>("/api/admits/canvas", action === "make" ? { action, ids: need, confirm: true } : { action });
      onDone(o);
      const ok = (o.made || []).filter((x: any) => x.ok).length, bad = (o.made || []).filter((x: any) => !x.ok);
      toast(action === "check" ? (o.found ? `Found ${plural(o.found, "Canvas account")} already there.` : "No Canvas accounts found for them yet.")
        : bad.length ? `Made ${ok}; ${bad.map((x: any) => `${x.name}: ${x.message}`).join("; ")}` : `Made ${plural(ok, "Canvas account")}.`, { kind: bad.length ? "error" : undefined });
    } catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(""); }
  };
  return (
    <Sheet flush title="Joining, step by step"
      hint="Where each coming student is, from their Blackbaud ID to their first day. Each step ticks itself as the page that does it finishes it.">
      <DataTable id="ad-journey" rows={coming} rowKey={(r: any) => r.ravenna_id} findText={(r: any) => r.name} findLabel="Find a student"
        noun={["student", "students"]} empty="No one matches."
        tools={d.admin ? <div className="ad-canvas">
          <Button size="small" busy={busy === "check"} onClick={() => canvas("check")}>Check Canvas</Button>
          <Button size="small" variant="primary" disabled={!need.length} busy={busy === "make"} onClick={() => canvas("make")}>
            {need.length ? `Make ${plural(need.length, "Canvas account")}` : "No Canvas accounts to make"}</Button>
        </div> : undefined}
        columns={[
          { key: "name", label: "Student", rowHeader: true, sort: (r: any) => r.name,
            render: (r: any) => d.progress[r.ravenna_id].checklist_id ? <Link to={`/transitions/case/${d.progress[r.ravenna_id].checklist_id}`}><Hl>{r.name}</Hl></Link> : <Hl>{r.name}</Hl> },
          ...STAGES.map(([k, label]) => ({ key: k, label, sort: (r: any) => (d.progress[r.ravenna_id][k] || [""])[0],
            render: (r: any) => <Stage v={d.progress[r.ravenna_id][k]} /> })),
        ]} />
    </Sheet>
  );
}

// Joining checklists (Arrivals & exits) for next year's new students: choose them, then their first day.
function Joining({ d, rows, onDone }: { d: any; rows: any[]; onDone: (o: any) => void }) {
  const coming = rows.filter((r) => r.status !== "withdrew");
  const have: Record<string, { id: string; status: string }> = d.checklists || {};
  const open = coming.filter((r) => !have[r.ravenna_id]);
  const [picked, setPicked] = useState<Set<string>>(() => new Set(open.map((r) => r.ravenna_id)));
  const [day, setDay] = useState("");
  const [busy, setBusy] = useState(false);
  const [, go] = useStep("join");
  const chosen = open.filter((r) => picked.has(r.ravenna_id));
  const start = async () => {
    setBusy(true);
    try {
      const o = await api<any>("/api/admits/checklists", { ids: chosen.map((r) => r.ravenna_id), date: day });
      onDone(o); toast(`${plural(o.made, "checklist")} started.`); go(null);
    } catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(false); }
  };
  const started = coming.filter((r) => have[r.ravenna_id]);
  return (
    <Sheet title="Joining checklists"
      hint="A checklist for each new student in Arrivals & exits: classes, an advisor, accommodations, their 4-year plan, records from their last school, and who needs to know. If someone stops coming, their checklist says so.">
      {started.length ? <p className="u-small">{plural(started.length, "student")} already {started.length === 1 ? "has" : "have"} one: <Link to="/transitions">open Arrivals & exits</Link>.</p> : null}
      {open.length ? <Steps id="join" label="Start joining checklists"
        steps={[
          { key: "who", title: "Choose the students", ready: chosen.length ? true : "Tick at least one student.", body:
            <DataTable id="ad-join" rows={open} rowKey={(r: any) => r.ravenna_id} noun={["student", "students"]} findText={(r: any) => r.name} findLabel="Find a student"
              pick={{ has: (r: any) => picked.has(r.ravenna_id), label: (r: any) => r.name,
                set: (rs: any[], on: boolean) => setPicked((p) => { const n = new Set(p); rs.forEach((r) => (on ? n.add(r.ravenna_id) : n.delete(r.ravenna_id))); return n; }) }}
              columns={[
                { key: "name", label: "Student", rowHeader: true, sort: (r: any) => r.name, render: (r: any) => <Hl>{r.name}</Hl> },
                { key: "grade", label: "Grade", sort: (r: any) => r.grade_n || 0, render: (r: any) => r.grade },
              ]} /> },
          { key: "when", title: "Their first day, then start", ready: day ? true : "Give their first day.", body: <div className="u-stack">
            <Labelled label="First day">{(id) => <TextInput id={id} type="date" value={day} onChange={setDay} />}</Labelled>
            <Review items={[["Joining checklists to start", chosen.length]]}
              note="Each opens in Arrivals & exits for the people who handle it. Steps tick themselves off as they're done in Insights." />
            <p className="u-small">{chosen.map((r) => r.name).join(", ")}</p>
          </div> },
        ]}
        finish={<Button variant="primary" disabled={!chosen.length || !day} busy={busy && "Starting…"} onClick={start}>Start {plural(chosen.length, "checklist")}</Button>} />
        : <p className="u-small">Everyone coming has a joining checklist.</p>}
    </Sheet>
  );
}

function Setup({ d, onSaved }: { d: any; onSaved: (o: any) => void }) {
  const [f, setF] = useState<any>(() => ({ ...d.config, api_key: "" }));
  const [busy, setBusy] = useState(false);
  const up = (k: string) => (v: any) => setF((x: any) => ({ ...x, [k]: v }));
  const save = async () => {
    setBusy(true);
    const body: any = { ...f };
    if (!body.api_key || !d.admin) delete body.api_key;
    if (!d.admin || body.direct === d.config.direct) delete body.direct;
    try { onSaved(await api<any>("/api/admits", body)); setF((x: any) => ({ ...x, api_key: "" })); toast("Saved."); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(false); }
  };
  const text = (k: string, label: string, hint?: string) =>
    <Labelled label={label} hint={hint}>{(id) => <TextInput id={id} value={f[k] || ""} onChange={up(k)} spellCheck={false} />}</Labelled>;
  return (
    <Sheet title="Setup" tone="setup" hint="What goes in Blackbaud's columns. Match what your past imports used.">
      <FieldGroup title="Ravenna">
        {d.admin ? <Labelled label={`Ravenna API key${d.connected ? " (saved; paste to replace)" : ""}`} hint="In Ravenna: Setup → API tokens.">{(id) => <TextInput id={id} type="password" value={f.api_key} onChange={up("api_key")} autoComplete="off" />}</Labelled> : null}
        {text("enter_year", "Year they enroll for", "As Blackbaud labels it, like 2027 - 2028.")}
        {text("current_year", "This school year (for sending schools)")}
      </FieldGroup>
      <FieldGroup title="Blackbaud IDs">
        <Labelled label="Student's Blackbaud ID" hint={f.host_id === "{generated}" ? "Class year, the year of school they start in (9th is 1), then the next number from 101: 292103. The same value is their host ID and student ID, and stays theirs." : "{student_id} (Ravenna's student ID) or {applicant_id}."}>{(id) =>
          <Select id={id} value={["{generated}", "{student_id}", "{applicant_id}"].includes(f.host_id) ? f.host_id : "custom"}
            onChange={(v: string) => up("host_id")(v === "custom" ? (d.config.host_id || "{student_id}") : v)}
            options={[["{generated}", "Generated (292103)"], ["{student_id}", "Ravenna's student ID"], ["{applicant_id}", "Ravenna's applicant ID"],
              ...(["{generated}", "{student_id}", "{applicant_id}"].includes(d.config.host_id) ? [] : [["custom", d.config.host_id] as [string, string]])]} />}</Labelled>
        {text("parent_host_id", "Parent's Blackbaud ID", "{host_id} (the student's) and {n} (1, 2...): 292103's parents are 2921031 and 2921032.")}
      </FieldGroup>
      <FieldGroup title="Enrollment">
        {text("level", "Level")}
        {text("checklist", "Checklist")}
        {text("candidate_status", "Candidate status")}
        {text("current_role", "Current role")}
        {text("decision", "Decision")}
      </FieldGroup>
      <FieldGroup title="Families">
        {text("adult_rel_type", "Parent's relationship")}
        {text("child_rel_type", "Student's relationship")}
        {text("resides_with", "Resides with")}
        {text("spouse_rel_type", "Spouses' relationship", "For two parents in one household. Empty: no Spouses file rows.")}
        {text("parent_roles", "Parents' roles in Blackbaud", "A parent already in Blackbaud with one of these roles (a brother's or sister's, matched by email and name) isn't added again: the new student's relationship uses their ID.")}
      </FieldGroup>
      {d.admin ? <FieldGroup title="Adding them to Blackbaud">
        <Full><Switch checked={!!f.direct} onChange={up("direct")} label="Add new students to Blackbaud directly, instead of the first files" /></Full>
        <Full><p className="u-small u-muted">Off: you import the files, as now. On: Insights admins can add each new student (with their Blackbaud ID), their candidate record, new parents and the family relationships straight into Blackbaud, as themselves, after a preview. Candidate roles, decisions, sending schools and parents' addresses and phones still come from the files.</p></Full>
      </FieldGroup> : null}
      <FieldGroup title="How Blackbaud writes them">
        <Labelled label="Grades">{(id) => <Select id={id} value={f.grade_labels} onChange={up("grade_labels")} options={[["ordinal", "9th"], ["number", "9"], ["grade", "Grade 9"]]} />}</Labelled>
        <Labelled label="Dates">{(id) => <Select id={id} value={f.date_format} onChange={up("date_format")} options={[["MM/DD/YYYY", "02/19/2027"], ["YYYY-MM-DD", "2027-02-19"]]} />}</Labelled>
      </FieldGroup>
      <p><Button busy={busy} onClick={save}>Save</Button></p>
    </Sheet>
  );
}
