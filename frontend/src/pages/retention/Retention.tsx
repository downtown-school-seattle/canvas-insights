// Data retention: the school's policy written from its rules, a check of
// where things stand, and the actions an admin takes from it. Nothing here
// runs by itself. See insights/retention.py.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { api } from "../../lib/api";
import { appName } from "../../lib/boot";
import { remember } from "../../shell/Find";
import { Button, Check, Figure, Figures, Labelled, Loading, Notice, NumberInput, PageHead, Sheet, Switch, Tag, TextInput, plural } from "../../ui/basics";
import { Review, Steps, useStep } from "../../ui/steps";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import "./retention.css";
import { tasksChanged } from "../../ui/tasks";

const KEY = ["/api/retention"];
const when = (s: string) => new Date(s).toLocaleString(undefined, { month: "short", day: "numeric", year: "numeric" });
const LEVEL: Record<string, ["red" | "amber" | "green" | "ink", string]> = { act: ["red", "To do"], review: ["amber", "To look at"], ok: ["green", "In line"], setup: ["ink", "Set up"] };

export default function Retention() {
  const qc = useQueryClient();
  const q = useQuery<any>({ queryKey: KEY });
  const [busy, setBusy] = useState("");
  useEffect(() => { document.title = `Data retention · ${appName()}`; remember("Data retention"); }, []);
  if (q.isPending) return <><PageHead kicker="Admin" title="Data retention" /><Loading /></>;
  if (q.error) return <><PageHead kicker="Admin" title="Data retention" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  const set = (o: any) => qc.setQueryData(KEY, o);
  const last = d.last;
  const post = async (path: string, body: any, label: string, said = "Done.") => {
    setBusy(label);
    try {
      const o = await api<any>(path, body); set(o);
      if (o.task) tasksChanged();
      const failed = Object.values(o.results || {}).filter((r: any) => !r.ok) as any[];
      toast(failed.length ? `${failed.length} didn't go through: ${failed[0].message}` : said, failed.length ? { kind: "error" } : {});
      return o;
    } catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(""); }
  };
  const findings: any[] = (last?.findings || []).filter((f: any) => !f.rule.startsWith("review:"));
  const actsOn = (f: any) => (f.items || []).length && ((f.rule === "former_accounts" && f.level === "act") || f.rule === "dormant");
  const lists = findings.filter(actsOn);
  const others = findings.filter((f) => !actsOn(f));
  const reviews: any[] = (last?.findings || []).filter((f: any) => f.rule.startsWith("review:"));
  return (
    <div className="rt-page">
      <PageHead kicker="Admin" title="Data retention" actions={<Button variant="primary" busy={busy === "check"} onClick={() => post("/api/retention", { check: true }, "check", "Checked.")}>{last ? "Check again" : "Check now"}</Button>} />
      <div className="u-stack">
        <Policy d={d} onSaved={set} />
        {last ? <Sheet title={`Checked ${when(last.at)}${last.by ? ` by ${last.by}` : ""}`}>
          {(last.problems || []).map((p: string) => <Notice key={p} tone="warn">{p}</Notice>)}
          <Figures>{Object.entries(LEVEL).filter(([k]) => k !== "setup").map(([k, [, label]]) => <Figure key={k} value={last.counts[k] || 0} label={label} hot={k === "act" && !!last.counts[k]} />)}</Figures>
        </Sheet> : <Notice>Check to see where the school's accounts and Insights' own records stand against the policy.</Notice>}
        {lists.map((f, i) => <Finding key={`${f.rule}${i}`} f={f} d={d} busy={busy} post={post} />)}
        {others.length ? <Sheet title="Other records" hint="Parts of the policy with nothing to tick here: where each stands, and where to fix it.">
          <ul className="rt-others">{others.map((f, i) => <li key={`${f.rule}${i}`}>
            <Tag tone={LEVEL[f.level][0]}>{LEVEL[f.level][1]}</Tag>
            <span><strong>{d.rules[f.rule]?.title || f.rule}</strong><span className="u-small u-muted u-line">{f.text}</span></span>
            <span className="rt-do">
              {f.rule === "history" && f.count ? <Button size="small" busy={busy === "trim"} onClick={() => post("/api/retention/act", { action: "trim_history" }, "trim", "Deleted.")}>Delete {plural(f.count, "old entry", "old entries")}</Button> : null}
              {f.href ? <Link to={f.href}>{f.href.startsWith("/settings") ? "Open it in Settings" : "Open Account changes"}</Link> : null}
            </span>
          </li>)}</ul>
        </Sheet> : null}
        {reviews.length ? <Sheet title="Each year, by hand" hint="What Insights can't see. Tick each one once you've reviewed it this year.">
          <ul className="rt-reviews">{reviews.map((f) => { const k = f.rule.slice(7); return <li key={k}>
            <Tag tone={LEVEL[f.level][0]}>{LEVEL[f.level][1]}</Tag><span>{d.reviews[k]}</span><span className="u-fine">{f.text}</span>
            <Button size="small" busy={busy === `rv:${k}`} onClick={() => post("/api/retention/act", { action: "reviewed", key: k }, `rv:${k}`, "Noted.")}>Reviewed today</Button>
          </li>; })}</ul>
        </Sheet> : null}
      </div>
    </div>
  );
}

function Policy({ d, onSaved }: { d: any; onSaved: (o: any) => void }) {
  const [rules, setRules] = useState<any>(() => d.config.rules);
  const [to, setTo] = useState(d.config.drive_to || "");
  const [busy, setBusy] = useState("");
  const save = async (adopt = false) => {
    setBusy(adopt ? "adopt" : "save");
    try { onSaved(await api<any>("/api/retention", { rules, drive_to: to, ...(adopt ? { adopt: true } : {}) })); toast(adopt ? "Adopted." : "Saved."); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(""); }
  };
  const adopted = d.config.adopted;
  return (
    <Sheet title="The policy" hint={d.not_advice}>
      <div className="rt-policy">{d.policy.map((p: any) => <p key={p.key}><strong>{p.title}.</strong> {p.text}</p>)}</div>
      <p className="u-fine">{adopted?.at ? `Adopted ${when(adopted.at)} by ${adopted.by}.` : "Not adopted yet."}</p>
      <details className="rt-rules"><summary>Change the rules</summary>
        <div className="rt-grid">
          {Object.entries(d.rules).map(([k, r]: [string, any]) => <div key={k} className="rt-rule">
            <Switch checked={!!rules[k].on} onChange={(v) => setRules((x: any) => ({ ...x, [k]: { ...x[k], on: v } }))} label={r.title} />
            <Labelled label="Days" hint={r.checks}>{(id) => <NumberInput id={id} min={1} value={rules[k].days} onChange={(v) => setRules((x: any) => ({ ...x, [k]: { ...x[k], days: v } }))} />}</Labelled>
          </div>)}
          <Labelled label="Hand former staff's Drive files to" hint="Who receives them, unless you name someone else when you do it.">{(id) => <TextInput id={id} type="email" value={to} onChange={setTo} placeholder="head@yourschool.org" spellCheck={false} />}</Labelled>
        </div>
        <p className="u-row"><Button busy={busy === "save"} onClick={() => save()}>Save</Button></p>
      </details>
      <p><Button variant="primary" busy={busy === "adopt"} onClick={() => save(true)}>{adopted?.at ? "Adopt again (after changes)" : "Adopt this policy"}</Button></p>
    </Sheet>
  );
}

function Finding({ f, d, busy, post }: { f: any; d: any; busy: string; post: (p: string, b: any, l: string, s?: string) => Promise<any> }) {
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [confirm, setConfirm] = useState("");
  const [noFiles, setNoFiles] = useState(false);
  const [to, setTo] = useState(d.config.drive_to || "");
  const [, go] = useStep("leavers");
  const title = d.rules[f.rule]?.title || "Accounts";
  const items: any[] = f.items || [];
  const emails = [...picked];
  const chosen = items.filter((i) => picked.has(i.email));
  const waiting = chosen.filter((i) => !i.transfer);
  const leavers = f.rule === "former_accounts";
  const table = (
    <DataTable id={`rt-${f.rule}`} rows={items} rowKey={(i: any) => i.email} findText={(i: any) => `${i.name} ${i.email}`} findLabel="Find an account" noun={["account", "accounts"]}
      pick={{ has: (i: any) => picked.has(i.email), label: (i: any) => i.email,
        set: (rows: any[], on: boolean) => setPicked((p) => { const n = new Set(p); rows.forEach((i) => (on ? n.add(i.email) : n.delete(i.email))); return n; }) }}
      columns={[
        { key: "name", label: "Account", rowHeader: true, sort: (i: any) => i.email, render: (i: any) => <><Hl>{i.name || i.email}</Hl> <span className="u-fine">{i.email}</span></> },
        { key: "days", label: "Days", num: true, sort: (i: any) => i.days, render: (i: any) => <span title={i.how}>{i.days}</span> },
        { key: "how", label: "Counted from", render: (i: any) => <span className="u-small">{i.how}</span> },
        ...(leavers ? [{ key: "transfer", label: "Drive files", render: (i: any) => i.transfer ? <Tag tone="green">Handed on</Tag> : <span className="u-fine">Not yet</span> }] : []),
      ]} />
  );
  const remove = async () => {
    const o = await post("/api/retention/act", { action: "delete", emails, confirm, without_transfer: noFiles }, "delete", "Deleted.");
    if (o) { setPicked(new Set()); setConfirm(""); setNoFiles(false); go(null); }
  };
  return (
    <Sheet title={<span className="rt-h"><Tag tone={LEVEL[f.level][0]}>{LEVEL[f.level][1]}</Tag> {title}</span>} hint={f.text}>
      {leavers ? <Steps id="leavers" label="Delete the accounts of people who've left"
        steps={[
          { key: "pick", title: "Choose the accounts", ready: picked.size ? true : "Tick at least one account.", body: table },
          { key: "files", title: "Hand on their Drive files", ready: !waiting.length || noFiles ? true : "Hand on their files, or tick that none need it.", body: <div className="u-stack">
            <p className="u-small">{waiting.length ? `${plural(waiting.length, "account")} still ${waiting.length === 1 ? "has its" : "have their"} Drive files: ${waiting.map((i) => i.email).join(", ")}.` : "Every chosen account's files have been handed on."}</p>
            <div className="rt-act">
              <Labelled label="Hand their Drive files to">{(id) => <TextInput id={id} type="email" value={to} onChange={setTo} spellCheck={false} />}</Labelled>
              <Button disabled={!waiting.length || !to} busy={busy === "transfer"} onClick={() => post("/api/retention/act", { action: "transfer", emails: waiting.map((i) => i.email), to }, "transfer", "Started. Google may take a while: follow it in Running now, at the top, and you'll get a notification when it's done.")}>Hand on files ({waiting.length})</Button>
            </div>
            <Check checked={noFiles} onChange={setNoFiles}>None of their files need handing on</Check>
          </div> },
          { key: "delete", title: "Delete for good", body: <div className="u-stack">
            <Review items={[["Accounts to delete", chosen.length], ["Drive files handed on", chosen.length - waiting.length], ...(waiting.length ? [["Deleted with their files", waiting.length] as [string, number]] : [])]}
              note="Google can restore a deleted account for 20 days. After that its email and files are gone." />
            <p className="u-small">{chosen.map((i) => i.email).join(", ")}</p>
            <div className="rt-confirm"><Labelled label={`Type ${chosen.length} to delete`}>{(id) => <TextInput id={id} value={confirm} onChange={setConfirm} inputMode="numeric" />}</Labelled></div>
          </div> },
        ]}
        finish={<Button variant="danger" disabled={!chosen.length || confirm !== String(chosen.length)} busy={busy === "delete" && "Deleting…"} onClick={remove}>Delete {plural(chosen.length, "account")}</Button>} />
      : <>
        {table}
        <p><Button disabled={!emails.length} busy={busy === "suspend"} onClick={() => post("/api/retention/act", { action: "suspend", emails }, "suspend", "Suspended.")}>Suspend {plural(emails.length, "account")}</Button></p>
      </>}
    </Sheet>
  );
}
