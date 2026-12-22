// Accounts check: Blackbaud's people against their Canvas and Google
// Workspace accounts. Reports only; nothing here changes an account.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { api } from "../../lib/api";
import { remember } from "../../shell/Find";
import { Button, Empty, Figure, Figures, Loading, Notice, PageHead, Select, Sheet, Tag, TextInput } from "../../ui/basics";
import { Segmented } from "../../ui/pick";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import "./accounts.css";
import { appName } from "../../lib/boot";

const KEY = ["/api/accounts?setup=1"];
const when = (s: string) => new Date(s).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

export default function Accounts() {
  const qc = useQueryClient();
  const q = useQuery<any>({ queryKey: KEY });
  const [busy, setBusy] = useState("");
  const [show, setShow] = useState<string>("all");
  const [unit, setUnit] = useState("");
  useEffect(() => { document.title = `Accounts check · ${appName()}`; remember("Accounts check"); }, []);
  const rows: any[] = q.data?.last?.rows || [];
  const units = useMemo(() => [...new Set(rows.map((r) => r.unit).filter(Boolean))].sort(), [rows]);
  if (q.isPending) return <><PageHead kicker="Records" title="Accounts check" /><Loading /></>;
  if (q.error) return <><PageHead kicker="Records" title="Accounts check" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  const F: Record<string, string> = d.findings;
  const last = d.last;
  const run = async (extra: any = {}) => {
    setBusy("check");
    try { const o = await api<any>("/api/accounts", { ...extra, check: true }); qc.setQueryData(KEY, { ...d, config: o.config, last: o.last }); toast("Checked."); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(""); }
  };
  const shown = rows.filter((r) => (show === "all" || r.findings.includes(show)) && (!unit || r.unit === unit));
  return (
    <div className="ac-accounts">
      <PageHead kicker="Records" title="Accounts check" actions={<Button variant="primary" busy={busy === "check"} onClick={() => run()}>{last ? "Check again" : "Check now"}</Button>} />
      <div className="u-stack">
        {last ? <Sheet title={`Checked ${when(last.at)}${last.by ? ` by ${last.by}` : ""}`} hint={`Blackbaud's ${last.people} current students and staff, against ${last.canvas} Canvas accounts${last.google !== null ? ` and ${last.google} Google accounts` : ""}. This only reports; change accounts in Canvas, Google Admin or Patronum.`}>
          <Figures>{Object.entries(F).filter(([k]) => last.google !== null || !k.includes("google")).map(([k, label]) =>
            <Figure key={k} value={last.counts[k] || 0} label={label} hot={!!last.counts[k]} />)}</Figures>
        </Sheet> : <Notice>Check now to compare Blackbaud's people with their Canvas{d.config.google_admin ? " and Google" : ""} accounts.</Notice>}
        {last && rows.length ? <Sheet flush title="People to look at">
          <DataTable id="acc" rows={shown} rowKey={(r: any) => `${r.email}|${r.findings.join()}`} findText={(r: any) => `${r.name} ${r.email}`} findLabel="Find a person"
            noun={["person", "people"]} empty="No one matches."
            tools={<div className="acc-tools">
              <Segmented label="Show" small value={show} onChange={setShow} options={[["all", "All"], ...Object.entries(F).filter(([k]) => last.counts[k]).map(([k, l]) => [k, l] as [string, string])]} />
              {units.length > 1 ? <Select aria-label="Google organizational unit" value={unit} onChange={setUnit} options={[["", "Every unit"], ...units.map((u) => [u, u] as [string, string])]} /> : null}
            </div>}
            columns={[
              { key: "name", label: "Person", rowHeader: true, sort: (r: any) => r.name, render: (r: any) => <><Hl>{r.name || "(no name)"}</Hl>{r.kind ? <span className="u-fine"> {r.kind}</span> : null}</> },
              { key: "email", label: "Email", sort: (r: any) => r.email, render: (r: any) => <span className="u-small"><Hl>{r.email}</Hl></span> },
              { key: "canvas", label: "Canvas", render: (r: any) => r.canvas ? "Yes" : <strong>None</strong> },
              { key: "google", label: "Google", render: (r: any) => r.google === "" ? <span className="u-muted">Not checked</span> : r.google === "none" ? <strong>None</strong> : r.google === "suspended" ? "Suspended" : "Active" },
              { key: "unit", label: "Unit", sort: (r: any) => r.unit, render: (r: any) => <span className="u-small">{r.unit}</span> },
              { key: "findings", label: "What to look at", render: (r: any) => <span className="acc-finds">{r.findings.map((f: string) => <Tag key={f} tone={f.startsWith("left") ? "amber" : "red"}>{F[f]}</Tag>)}</span> },
            ]} />
        </Sheet> : last ? <Empty title="Everyone matches">Every Blackbaud person has their accounts, and no account is left over.</Empty> : null}
        <Setup d={d} onSaved={(cfg) => qc.setQueryData(KEY, { ...d, config: cfg })} />
      </div>
    </div>
  );
}

function Setup({ d, onSaved }: { d: any; onSaved: (cfg: any) => void }) {
  const [admin, setAdmin] = useState(d.config.google_admin || "");
  const [roles, setRoles] = useState((d.config.staff_roles || []).join(", "));
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try { const o = await api<any>("/api/accounts", { google_admin: admin, staff_roles: roles.split(",").map((s: string) => s.trim()).filter(Boolean) }); onSaved(o.config); toast("Saved."); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(false); }
  };
  return (
    <Sheet title="What's checked" hint="Blackbaud's current students, and staff in the roles below. Google Workspace is read only once it's set up here.">
      <div className="acc-setup">
        <label className="u-label" htmlFor="accRoles">Blackbaud staff roles</label>
        <TextInput id="accRoles" value={roles} onChange={setRoles} placeholder="Faculty, Staff" />
        <label className="u-label" htmlFor="accAdmin">Google Workspace admin to read as</label>
        <TextInput id="accAdmin" type="email" value={admin} onChange={setAdmin} placeholder="it@yourschool.org" spellCheck={false} />
      </div>
      <details className="acc-how"><summary>Setting up Google</summary>
        <ol>
          <li>In the Google Admin console: Security → Access and data control → API controls → <strong>Manage domain-wide delegation</strong> → Add new.</li>
          <li>Client ID: the service account's unique ID{d.service_account ? <> (for <code>{d.service_account}</code>: <code>gcloud iam service-accounts describe {d.service_account} --format='value(uniqueId)'</code>)</> : null}.</li>
          <li>OAuth scope, only this one (read-only): <code>{d.scope}</code></li>
          <li>Above, name a Workspace admin who can see users. Insights reads the directory as them, and never changes it.</li>
        </ol></details>
      <p><Button busy={busy} onClick={save}>Save</Button></p>
    </Sheet>
  );
}
