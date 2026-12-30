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
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import "./admits.css";

const KEY = ["/api/admits"];
const when = (s: string) => new Date(s).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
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
          hint="Import these in Blackbaud (Core → Import), in order: candidates and parents first, then relationships, roles, decisions and sending schools. They're made from Ravenna when you download them and never kept.">
          <div className="ad-files">
            <Segmented label="Students" small value={which} onChange={setWhich} options={[["new", `New (${last.counts.new || 0})`], ["all", "Everyone enrolling"]]} />
            <ButtonLink variant="primary" href={`/api/admits/files/all${qs}`}>Download all six</ButtonLink>
            {Object.entries(d.files).map(([k, label]) => <ButtonLink key={k} size="small" href={`/api/admits/files/${k}${qs}`}>{label as string}</ButtonLink>)}
          </div>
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
      <div className="ad-setup">
        {d.admin ? <Labelled label={`Ravenna API key${d.connected ? " (saved; paste to replace)" : ""}`} hint="In Ravenna: Setup → API tokens.">{(id) => <TextInput id={id} type="password" value={f.api_key} onChange={up("api_key")} autoComplete="off" />}</Labelled> : null}
        {text("host_id", "Student's Blackbaud ID", "{student_id} (Ravenna's student ID) or {applicant_id}.")}
        {text("parent_host_id", "Parent's Blackbaud ID", "{host_id} (the student's) and {n} (1, 2...).")}
        {text("enter_year", "Year they enroll for", "As Blackbaud labels it, like 2027 - 2028.")}
        {text("current_year", "This school year (for sending schools)")}
        {text("level", "Level")}
        {text("checklist", "Checklist")}
        {text("candidate_status", "Candidate status")}
        {text("current_role", "Current role")}
        {text("decision", "Decision")}
        {text("adult_rel_type", "Parent's relationship")}
        {text("child_rel_type", "Student's relationship")}
        {text("resides_with", "Resides with")}
        <Labelled label="Grades">{(id) => <Select id={id} value={f.grade_labels} onChange={up("grade_labels")} options={[["ordinal", "9th"], ["number", "9"], ["grade", "Grade 9"]]} />}</Labelled>
        <Labelled label="Dates">{(id) => <Select id={id} value={f.date_format} onChange={up("date_format")} options={[["MM/DD/YYYY", "02/19/2027"], ["YYYY-MM-DD", "2027-02-19"]]} />}</Labelled>
      </div>
      <p><Button busy={busy} onClick={save}>Save</Button></p>
    </Sheet>
  );
}
