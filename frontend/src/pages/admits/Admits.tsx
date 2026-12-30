// New students from Ravenna: admitted students who are coming, compared with
// Blackbaud, and the six Blackbaud import files for the new ones. Reads only;
// see insights/admits.py for what's read from Ravenna and what never is.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { appName } from "../../lib/boot";
import { remember } from "../../shell/Find";
import { Button, ButtonLink, Empty, Figure, Figures, Labelled, Loading, Notice, PageHead, Select, Sheet, Tag, TextInput } from "../../ui/basics";
import { Segmented } from "../../ui/pick";
import { FieldGroup } from "../../ui/fieldgroup";
import { Review, Steps } from "../../ui/steps";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import "./admits.css";

const KEY = ["/api/admits"];
const when = (s: string) => new Date(s).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
// What each Blackbaud import file holds, in the order Blackbaud needs them (insights/admits.py FILES).
const HOLDS: Record<string, string> = {
  candidates: "Each student: Blackbaud ID, name, gender, birthday.",
  parents: "Each parent: name, address, phones, email, work.",
  relationships: "Who is whose parent, and who the student lives with.",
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
              { key: "host_id", label: "Blackbaud ID", sort: (r: any) => r.host_id, render: (r: any) => <span className="u-small">{r.host_id}{r.blackbaud ? ` (Blackbaud has ${r.blackbaud})` : ""}</span> },
              { key: "status", label: "", srLabel: "Found", sort: (r: any) => r.status, render: (r: any) => <Tag tone={TONE[r.status]}>{d.status[r.status]}</Tag> },
            ]} />
        </Sheet> : last ? <Empty title="No one enrolling yet">Ravenna lists no students who are enrolling.</Empty> : null}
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
                  note="Check each file in Blackbaud's import preview before you accept it." />
              </div> },
            ]}
            finish={<ButtonLink variant="primary" href={`/api/admits/files/all${qs}`}>Download all six</ButtonLink>} />
        </Sheet> : null}
        <Setup d={d} onSaved={(o) => qc.setQueryData(KEY, o)} />
      </div>
    </div>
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
        {text("host_id", "Student's Blackbaud ID", "{student_id} (Ravenna's student ID) or {applicant_id}.")}
        {text("parent_host_id", "Parent's Blackbaud ID", "{host_id} (the student's) and {n} (1, 2...).")}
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
      </FieldGroup>
      <FieldGroup title="How Blackbaud writes them">
        <Labelled label="Grades">{(id) => <Select id={id} value={f.grade_labels} onChange={up("grade_labels")} options={[["ordinal", "9th"], ["number", "9"], ["grade", "Grade 9"]]} />}</Labelled>
        <Labelled label="Dates">{(id) => <Select id={id} value={f.date_format} onChange={up("date_format")} options={[["MM/DD/YYYY", "02/19/2027"], ["YYYY-MM-DD", "2027-02-19"]]} />}</Labelled>
      </FieldGroup>
      <p><Button busy={busy} onClick={save}>Save</Button></p>
    </Sheet>
  );
}
