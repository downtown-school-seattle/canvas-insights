// Settings → What Insights does → Student records: which system the school's
// classes, rosters and students come from (Blackbaud or Veracross), and,
// for Veracross, its connection: the school route and an OAuth application's
// client ID, secret and scopes. The ID and secret are never shown again.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import { api } from "../../lib/api";
import { Button, Loading, Notice } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { toast } from "../../ui/toast";
import { AutoSave, Section, Text } from "./kit";

const BLACKBAUD_ONLY = "Academic records, official notes, class attendance flags, recording planned absences and class times on Home";

export function StudentRecords({ area }: { area: any }) {
  const f = area.fields;
  const [sis, setSis] = useState<string>(f.sis ? f.sis.value || "blackbaud" : "blackbaud");
  const name = useId();
  return (<>
    <Section title="Student records" hint="Where Insights reads school years, classes, rosters, students and advisors. It only reads; nothing is changed in either system.">
      <fieldset className="field"><legend className="visually-hidden">Student records system</legend>
        {[["blackbaud", "Blackbaud", "Set up on Records → Blackbaud."],
          ["veracross", "Veracross", "Read-only. " + BLACKBAUD_ONLY + " still need Blackbaud."]].map(([v, label, hint]) => (
          <label key={v} className="check"><input type="radio" name={name} value={v} checked={sis === v} onChange={() => setSis(v)} /> {label}<span className="hint"> {hint}</span></label>))}
      </fieldset>
      <AutoSave area={area.key} values={{ sis }} />
    </Section>
    {sis === "veracross" ? <Section title="Veracross connection" hint="Your Veracross admin makes an OAuth application for Insights (Client Credentials) with the scopes below, then gives you its client ID and secret. The guide is docs/VERACROSS.md in Insights' code."><VeracrossConnection /></Section> : null}
  </>);
}

function VeracrossConnection() {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const q = useQuery<any>({ queryKey: ["/api/veracross/setup"] });
  const [v, setV] = useState({ route: "", client_id: "", client_secret: "", scopes: "" });
  const [busy, setBusy] = useState("");
  const [rows, setRows] = useState<any[] | null>(null);
  if (q.isPending) return <Loading />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const c = q.data.connection;
  const save = async () => {
    setBusy("save");
    try {
      qc.setQueryData(["/api/veracross/setup"], await api<any>("/api/veracross/setup", { ...v, scopes: v.scopes || q.data.default_scopes }));
      setV({ route: "", client_id: "", client_secret: "", scopes: "" });
      toast("Connected to Veracross.");
    } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  const check = async () => {
    setBusy("check");
    try { setRows((await api<any>("/api/veracross/check", {})).rows); } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  const drop = async () => {
    if (!(await confirm({ title: "Disconnect Veracross?", body: "Insights stops reading classes and rosters until someone connects it again. Nothing in Veracross changes.", yes: "Disconnect", no: "Keep it" }))) return;
    setBusy("drop");
    try { qc.setQueryData(["/api/veracross/setup"], await api<any>("/api/veracross/disconnect", {})); setRows(null); toast("Disconnected."); }
    catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  return (
    <div className="vc-connection">
      {c ? <>
        <p>Connected to <strong>{c.route}</strong> (client ending {c.client_hint}) by {c.connected_by || "an admin"}.</p>
        <p><Button busy={busy === "check" && "Checking…"} onClick={check}>Check the connection</Button>
          <Button variant="quiet" busy={busy === "drop" && "Disconnecting…"} onClick={drop}>Disconnect</Button></p>
        {rows ? <ul className="plain check-lines">{rows.map((r) => <li key={r.name} className={`check-line st-${r.ok ? "ok" : "fail"}`}>
          <span className="check-icon" aria-hidden="true">{r.ok ? "✓" : "✕"}</span>
          <div><strong>{r.name}</strong><span className="visually-hidden"> ({r.ok ? "ok" : "problem"})</span><p className="check-detail">{r.detail}</p></div></li>)}</ul> : null}
        <h3>Replace the connection</h3>
      </> : null}
      <Text label="School route" hint="The short name in your Veracross web address: accounts.veracross.com/<route>." spellCheck={false} value={v.route} onChange={(x) => setV({ ...v, route: x.trim() })} />
      <Text label="Client ID" spellCheck={false} autoComplete="off" value={v.client_id} onChange={(x) => setV({ ...v, client_id: x })} />
      <Text label="Client secret" type="password" autoComplete="new-password" value={v.client_secret} onChange={(x) => setV({ ...v, client_secret: x })} />
      <Text label="Scopes" hint="As approved on the OAuth application, separated by spaces." spellCheck={false} placeholder={q.data.default_scopes} value={v.scopes} onChange={(x) => setV({ ...v, scopes: x })} />
      <p><Button busy={busy === "save" && "Connecting…"} disabled={!v.route || !v.client_id || !v.client_secret} onClick={save}>{c ? "Replace" : "Connect"}</Button></p>
    </div>
  );
}
