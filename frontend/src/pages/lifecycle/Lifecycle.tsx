// Account changes: what Google Workspace (and JumpCloud) need so they match
// the school's records, made here by an admin or each night by the accounts
// job, plus the door-access, sign-in and Blackbaud lists. See
// insights/lifecycle.py for what's checked and the guardrails.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { api } from "../../lib/api";
import { appName } from "../../lib/boot";
import { remember } from "../../shell/Find";
import { Button, ButtonLink, Check, Empty, Figure, Figures, Labelled, Loading, Notice, NumberInput, PageHead, Select, Sheet, Switch, Tag, TextArea, TextInput, plural } from "../../ui/basics";
import { Segmented } from "../../ui/pick";
import { FieldGroup, Full } from "../../ui/fieldgroup";
import { Review, Steps, useStep } from "../../ui/steps";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import "./lifecycle.css";

const KEY = ["/api/lifecycle"];
const when = (s: string) => new Date(s).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const day = (s: string) => (s ? new Date(s + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "");
const TONE: Record<string, "green" | "amber" | "ink" | "mark"> = { ready: "mark", waiting: "amber", held: "ink", done: "green" };
const STATE: Record<string, string> = { ready: "Ready", waiting: "Waiting", held: "Held", done: "Done" };

export default function Lifecycle() {
  const qc = useQueryClient();
  const q = useQuery<any>({ queryKey: KEY });
  const [busy, setBusy] = useState("");
  const [show, setShow] = useState<string>("ready");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [passwords, setPasswords] = useState<[string, string][]>([]);
  const [, go] = useStep("make");
  useEffect(() => { document.title = `Account changes · ${appName()}`; remember("Account changes"); }, []);
  const plan = q.data?.plan;
  const changes: any[] = useMemo(() => (plan?.actions || []).filter((a: any) => !["door", "signin"].includes(a.system)), [plan]);
  if (q.isPending) return <><PageHead kicker="Admin" title="Account changes" /><Loading /></>;
  if (q.error) return <><PageHead kicker="Admin" title="Account changes" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  const set = (o: any) => qc.setQueryData(KEY, o);
  const run = async () => {
    setBusy("check");
    try { set(await api<any>("/api/lifecycle", { check: true })); setPicked(new Set()); toast("Checked."); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(""); }
  };
  const shown = changes.filter((a) => show === "all" || a.status === show);
  const chosen = changes.filter((a) => picked.has(a.id) && a.status === "ready" && a.verb !== "needs_email");
  const needsBlackbaud = chosen.some((a) => a.system === "blackbaud") && !d.blackbaud_me;
  const make = async () => {
    setBusy("apply");
    try {
      const o = await api<any>("/api/lifecycle/apply", { ids: chosen.map((a) => a.id) });
      set(o);
      const pw = Object.entries(o.results || {}).flatMap(([id, r]: [string, any]) => r.password ? [[changes.find((a) => a.id === id)?.email || id, r.password] as [string, string]] : []);
      setPasswords(pw);
      const failed = Object.values(o.results || {}).filter((r: any) => !r.ok) as any[];
      toast(failed.length ? `${plural(o.done, "change")} made; ${failed.length} didn't go through: ${failed[0].message}` : `${plural(o.done, "change")} made.`,
        failed.length ? { kind: "error" } : {});
      setPicked(new Set());
      go(null);
    } catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(""); }
  };
  // What the review step lists: each kind of change, with how many.
  const summary = Object.entries(chosen.reduce((m: Record<string, number>, a) => {
    const k = `${d.verbs[a.verb]} in ${d.systems[a.system]}`; m[k] = (m[k] || 0) + 1; return m;
  }, {}));
  const signIn = async () => {
    try { const o = await api<any>("/api/blackbaud/link", { purpose: "me" }); window.open(o.url, "_blank", "noopener"); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
  };
  const counts = plan?.counts || {};
  return (
    <div className="lc-page">
      <PageHead kicker="Admin" title="Account changes" actions={<Button variant="primary" busy={busy === "check"} onClick={run}>{plan ? "Check again" : "Check now"}</Button>} />
      <div className="u-stack">
        {plan ? <Sheet title={`Checked ${when(plan.at)}${plan.by ? ` by ${plan.by}` : ""}`}
          hint={`The school's ${plan.people} current students and staff${plan.incoming ? ` (with ${plan.incoming} new student${plan.incoming === 1 ? "" : "s"} enrolled for next year)` : ""}, against ${plan.google !== null ? `${plan.google} Google accounts` : "Google (not set up)"}${plan.jumpcloud !== null ? ` and ${plan.jumpcloud} JumpCloud accounts` : ""}. Canvas accounts and classes are made from Courses & rosters; a leaver's classes from Arrivals & exits.`}>
          {plan.halted ? <Notice tone="warn">{plan.halted}</Notice> : null}
          {(plan.notes || []).map((n: string) => <Notice key={n}>{n}</Notice>)}
          <Figures>
            <Figure value={counts.ready || 0} label="Ready to make" hot={!!counts.ready} />
            <Figure value={counts.waiting || 0} label="Waiting (grace days)" />
            <Figure value={counts.held || 0} label="Held" />
          </Figures>
        </Sheet> : <Notice>Set up Google below, then check to see what each person's accounts need.</Notice>}

        {passwords.length ? <Sheet title="First passwords, shown once" tone="ask"
          hint="Each person changes theirs when they first sign in. Insights doesn't keep these: copy them now if you're handing them out.">
          <ul className="lc-pw">{passwords.map(([e, p]) => <li key={e}><span>{e}</span><code>{p}</code></li>)}</ul>
          <Button size="small" onClick={() => setPasswords([])}>Done</Button>
        </Sheet> : null}

        {plan ? <Sheet title="Changes">
          {changes.length ? <Steps id="make" label="Make account changes"
            steps={[
              { key: "pick", title: "Choose the changes", ready: chosen.length ? true : "Tick at least one change that's ready.", body:
                <DataTable id="lc" rows={shown} rowKey={(a: any) => a.id} findText={(a: any) => `${a.name} ${a.email} ${a.target}`} findLabel="Find a person"
                  noun={["change", "changes"]} empty="Nothing here."
                  pick={{ has: (a: any) => picked.has(a.id), label: (a: any) => `${d.verbs[a.verb]}: ${a.name || a.email}`,
                    disabled: (a: any) => a.status !== "ready" || a.verb === "needs_email",
                    set: (rows: any[], on: boolean) => setPicked((p) => { const n = new Set(p); rows.forEach((a) => (on && a.status === "ready" ? n.add(a.id) : n.delete(a.id))); return n; }) }}
                  tools={<Segmented label="Show" small value={show} onChange={setShow} options={[["ready", "Ready"], ["waiting", "Waiting"], ["held", "Held"], ["done", "Done"], ["all", "All"]]} />}
                  columns={[
                    { key: "name", label: "Person", rowHeader: true, sort: (a: any) => a.name, render: (a: any) => <><Hl>{a.name || a.email}</Hl>{a.kind ? <span className="u-fine"> {a.kind}{a.year ? ` ${a.year}` : ""}</span> : null}</> },
                    { key: "email", label: "Account", sort: (a: any) => a.email, render: (a: any) => <span className="u-small"><Hl>{a.email}</Hl></span> },
                    { key: "what", label: "Change", sort: (a: any) => a.system + a.verb, render: (a: any) => <><strong>{d.verbs[a.verb]}</strong><span className="u-small"> {d.systems[a.system]}{a.target && a.system !== "jumpcloud" ? `: ${a.target}` : ""}</span></> },
                    { key: "status", label: "When", sort: (a: any) => a.due || "", render: (a: any) => <><Tag tone={TONE[a.status]}>{STATE[a.status]}</Tag>{a.status === "waiting" ? <span className="u-fine"> from {day(a.due)}</span> : a.status === "held" ? <span className="u-fine"> until {day(a.held_until)}</span> : a.done?.auto ? <span className="u-fine"> by the job</span> : null}</> },
                    { key: "why", label: "Why", render: (a: any) => <span className="u-small">{a.why}{a.auto && d.config.automatic[a.auto] ? <Tag tone="ink">automatic</Tag> : null}</span> },
                  ]} /> },
              { key: "check", title: "Check, then make them", body: <div className="u-stack">
                {needsBlackbaud ? <Notice tone="warn">Writing emails to Blackbaud uses your own Blackbaud sign-in. <Button size="small" onClick={signIn}>Sign in to Blackbaud</Button></Notice> : null}
                <Review items={summary.map(([what, n]) => [what, n] as [string, number])}
                  note="Google changes go through the Workspace admin named in Setup; Blackbaud emails through your own Blackbaud sign-in. Each is listed in Changes in Canvas & Blackbaud. A new account's first password is shown here once. A suspended Google account can be restored in Google's Admin console." />
                <p className="u-small">{[...new Set(chosen.map((a) => a.name || a.email))].join(", ")}</p>
              </div> },
            ]}
            finish={<Button variant="primary" disabled={!chosen.length || needsBlackbaud} busy={busy === "apply" && "Making them…"} onClick={make}>Make {plural(chosen.length, "change")}</Button>} />
            : <Empty title="Nothing to change">Every account matches the school's records.</Empty>}
        </Sheet> : null}

        {plan ? <Lists d={d} onDone={set} /> : null}
        <People d={d} onDone={set} />
        <Setup d={d} onSaved={set} />
      </div>
    </div>
  );
}

function Lists({ d, onDone }: { d: any; onDone: (o: any) => void }) {
  const acts: any[] = d.plan.actions || [];
  const waiting = (sys: string) => acts.filter((a) => a.system === sys && a.status === "ready");
  const emails = acts.filter((a) => a.system === "blackbaud" && a.verb === "email" && a.status !== "done");
  const mark = async (sys: string) => {
    try { onDone(await api<any>("/api/lifecycle/exported", { ids: waiting(sys).map((a) => a.id) })); toast("Marked done."); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
  };
  return (
    <Sheet title="Lists for other systems" hint="Door access and ID cards, and the sign-in app, take a file of who's joined and who's left. Download it, import it there, then mark it done here so the next list starts fresh.">
      <div className="lc-lists">
        {[["door", "Door access & IDs"], ["signin", "Sign-in app"]].map(([sys, label]) => (
          <div key={sys} className="lc-list">
            <strong>{label}</strong>
            <span className="u-small">{plural(waiting(sys).length, "person", "people")} to add or take off</span>
            <span className="u-row">
              <ButtonLink size="small" href={`/api/lifecycle/export.csv?system=${sys}`}>Download</ButtonLink>
              <Button size="small" disabled={!waiting(sys).length} onClick={() => mark(sys)}>Mark done</Button>
            </span>
          </div>))}
        <div className="lc-list">
          <strong>Blackbaud emails</strong>
          <span className="u-small">{plural(emails.length, "person", "people")} whose email Blackbaud doesn't have. Make them from Changes, or import this file if Blackbaud doesn't keep them.</span>
          <span className="u-row"><ButtonLink size="small" href="/api/lifecycle/export.csv?system=blackbaud">Download</ButtonLink></span>
        </div>
      </div>
    </Sheet>
  );
}

function People({ d, onDone }: { d: any; onDone: (o: any) => void }) {
  const [email, setEmail] = useState("");
  const [end, setEnd] = useState("");
  const [hold, setHold] = useState("");
  const [left, setLeft] = useState(false);
  const [kind, setKind] = useState("staff");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      onDone(await api<any>("/api/lifecycle/person", { email, end_date: end, hold_until: hold, ...(left ? { left: true, kind } : {}) }));
      toast("Saved."); setEmail(""); setEnd(""); setHold(""); setLeft(false);
    } catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(false); }
  };
  return (
    <Sheet title="End dates and holds" hint="A temporary staff member's account closes on their end date. A hold keeps someone's account open past it (or after they leave the records) until the date you give. Someone who left before Insights started checking can be marked as left, and they're suspended after the grace days like anyone else.">
      {d.people.length ? <ul className="lc-people">{d.people.map((p: any) => <li key={p.email}>
        <strong>{p.name || p.email}</strong> <span className="u-small">{p.email}</span>
        {p.end_date ? <Tag tone="amber">ends {day(p.end_date)}</Tag> : null}{p.hold_until ? <Tag tone="ink">held until {day(p.hold_until)}</Tag> : null}
      </li>)}</ul> : null}
      <div className="lc-form">
        <Labelled label="Email">{(id) => <TextInput id={id} type="email" value={email} onChange={setEmail} placeholder="name@school.org" spellCheck={false} />}</Labelled>
        <Labelled label="End date">{(id) => <TextInput id={id} type="date" value={end} onChange={setEnd} />}</Labelled>
        <Labelled label="Hold until">{(id) => <TextInput id={id} type="date" value={hold} onChange={setHold} />}</Labelled>
        <Check checked={left} onChange={setLeft}>Mark as already left</Check>
        {left ? <Select aria-label="Student or staff" value={kind} onChange={setKind} options={[["staff", "Staff"], ["student", "Student"]]} /> : null}
      </div>
      <p><Button busy={busy} disabled={!email} onClick={save}>Save</Button></p>
    </Sheet>
  );
}

function Setup({ d, onSaved }: { d: any; onSaved: (o: any) => void }) {
  const c = d.config;
  const [f, setF] = useState<any>(() => ({ ...c, student_groups: (c.student_groups || []).join(", "), staff_groups: (c.staff_groups || []).join(", "),
    managed_units: (c.managed_units || []).join(", "), never: (c.never || []).join(", "), jumpcloud_groups: (c.jumpcloud_groups || []).join(", "), jumpcloud_key: "",
    staff_calendars: (c.staff_calendars || []).join(", "), student_calendars: (c.student_calendars || []).join(", "),
    unifi_staff_policies: (c.unifi_staff_policies || []).join(", "), unifi_student_policies: (c.unifi_student_policies || []).join(", "), unifi_key: "" }));
  const [busy, setBusy] = useState(false);
  const up = (k: string) => (v: any) => setF((x: any) => ({ ...x, [k]: v }));
  const save = async () => {
    setBusy(true);
    const body: any = { ...f, managed_units: f.managed_units.split(",").map((s: string) => s.trim()).filter(Boolean) };
    if (!body.jumpcloud_key) delete body.jumpcloud_key;
    if (!body.unifi_key) delete body.unifi_key;
    try { onSaved(await api<any>("/api/lifecycle", body)); setF((x: any) => ({ ...x, jumpcloud_key: "", unifi_key: "" })); toast("Saved."); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(false); }
  };
  const text = (k: string, label: string, hint?: string, placeholder?: string) =>
    <Labelled label={label} hint={hint}>{(id) => <TextInput id={id} value={f[k] || ""} onChange={up(k)} placeholder={placeholder} spellCheck={false} />}</Labelled>;
  return (
    <Sheet title="Setup" tone="setup" hint="How the school's accounts are named and organized, and what Insights may do by itself. Nothing happens automatically until it's switched on here, and then only in the accounts job (docs/SETUP.md).">
      <FieldGroup title="Google Workspace">
        <Full><Switch checked={!!f.google_on} onChange={up("google_on")} label="Google Workspace accounts" /></Full>
        {text("google_admin", "Workspace admin to act as", "The same admin as the accounts check, unless you name another.", "it@yourschool.org")}
        {text("domain", "Domain", undefined, "yourschool.org")}
      </FieldGroup>
      <FieldGroup title="Names for new accounts">
        {text("student_email", "Students' email pattern", "{first}, {last}, {f}, {l}, {year} (class year), {yy}, {domain}. Used only for students Blackbaud has no email for.")}
        {text("staff_email", "Staff email pattern")}
        <Full className="lc-checks">
          <Check checked={!!f.create_students} onChange={up("create_students")}>Make students' Google accounts</Check>
          <Check checked={!!f.create_staff} onChange={up("create_staff")}>Make staff's Google accounts (off if JumpCloud makes them)</Check>
        </Full>
      </FieldGroup>
      {d.incoming_supported ? <FieldGroup title="New students before their first day">
        <Full><p className="u-small u-muted">From this date, new students coming next year count as joining while they're still candidates in Blackbaud: their accounts, units and groups are made as if they'd started. A family's email is never used as theirs. Anyone who stops counting (withdrawn in Ravenna, say) is treated like anyone who leaves, after the grace days.</p></Full>
        {text("incoming_from", "Count new students from", "Month and day, like 08-01. Empty: wait until Blackbaud makes them students.", "08-01")}
        <Labelled label="Who counts" hint={f.incoming_by === "status" ? "Candidates with Blackbaud's status for enrolled." : "Once they're in Blackbaud. Without Ravenna set up, Blackbaud's status for enrolled decides."}>{(id) =>
          <Select id={id} value={f.incoming_by || "ravenna"} onChange={up("incoming_by")} options={[["ravenna", "Ravenna's coming students"], ["status", "Blackbaud's admissions status"]]} />}</Labelled>
        {text("incoming_status", "Blackbaud's status for enrolled", "The admissions status, as your school names it.", "Enrolled")}
      </FieldGroup> : null}
      <FieldGroup title="Where accounts live">
        {text("student_unit", "Students' unit", "{year} is the class year.", "/Students/{year}")}
        {text("staff_unit", "Staff's unit", undefined, "/Staff")}
        {text("former_unit", "Move leavers to (optional)", undefined, "/Former")}
        {text("managed_units", "Units Insights may suspend or move in", "Accounts anywhere else are never touched.", "/Students, /Staff")}
      </FieldGroup>
      <FieldGroup title="Groups">
        {text("student_groups", "Every student's groups", undefined, "students@yourschool.org")}
        {text("class_groups", "Class-year group pattern", undefined, "class-of-{year}@yourschool.org")}
        {text("staff_groups", "Every staff member's groups", undefined, "staff@yourschool.org")}
      </FieldGroup>
      <FieldGroup title="People who leave">
        <Labelled label="Grace days before suspending: students">{(id) => <NumberInput id={id} min={0} max={365} value={f.grace_student} onChange={up("grace_student")} />}</Labelled>
        <Labelled label="Grace days before suspending: staff">{(id) => <NumberInput id={id} min={0} max={365} value={f.grace_staff} onChange={up("grace_staff")} />}</Labelled>
        {text("graduates_unit", "Graduates' unit (optional)", "Graduates move here after their grace days, instead of being suspended straight away.", "/Alumni")}
        <Labelled label="Keep graduates' accounts for (days)" hint="Then suspended. 0 keeps them as alumni accounts.">{(id) => <NumberInput id={id} min={0} max={1095} value={f.graduates_keep_days} onChange={up("graduates_keep_days")} />}</Labelled>
        <Full>{text("never", "Never touch", "Shared and service accounts, and anyone else Insights should leave alone.", "office@yourschool.org, forms@yourschool.org")}</Full>
      </FieldGroup>
      <FieldGroup title="JumpCloud">
        <Full><Switch checked={!!f.jumpcloud_on} onChange={up("jumpcloud_on")} label="Staff accounts start in JumpCloud" /></Full>
        <Labelled label={`JumpCloud API key${d.jumpcloud_key ? " (saved; paste to replace)" : ""}`}
          hint="A service account's key (JumpCloud: Settings → Service Accounts), with a role that can create and suspend users. Not a person's own key.">{(id) => <TextInput id={id} type="password" value={f.jumpcloud_key} onChange={up("jumpcloud_key")} autoComplete="off" />}</Labelled>
        {text("jumpcloud_groups", "JumpCloud groups for new staff (IDs)", "Include the group that's bound to your Google Workspace directory: that's how JumpCloud makes their Google account.")}
        {f.jumpcloud_on ? <Full><p className="u-small u-muted">Staff who leave are suspended in JumpCloud, which suspends their Google account too, so Insights doesn't suspend staff in Google itself. Their Google groups still follow the rules here.</p></Full> : null}
      </FieldGroup>
      <FieldGroup title="Signatures">
        <Full><Switch checked={!!f.signatures_on} onChange={up("signatures_on")} label="Set everyone's Gmail signature from a template" /></Full>
        <Labelled label="Staff's signature" hint={`One line each. ${d.placeholders.map((p: string) => `{${p}}`).join(" ")}. Title, department and phone come from Google's directory; a line whose details are all empty is left out.`}>{(id) =>
          <TextArea id={id} rows={4} value={f.signature_staff || ""} onChange={up("signature_staff")} spellCheck={false} />}</Labelled>
        <Labelled label="Students' signature" hint="Empty: students' signatures are left alone.">{(id) =>
          <TextArea id={id} rows={4} value={f.signature_students || ""} onChange={up("signature_students")} spellCheck={false} />}</Labelled>
      </FieldGroup>
      <FieldGroup title="School calendars">
        {text("staff_calendars", "Added to every staff member's calendar list", "Calendar IDs (Google Calendar → the calendar's settings → Integrate calendar), separated by commas.", "events@yourschool.org")}
        {text("student_calendars", "Added to every student's calendar list", undefined, "schedule@yourschool.org")}
      </FieldGroup>
      <FieldGroup title="Class shared drives">
        <Full><Switch checked={!!f.drives_on} onChange={up("drives_on")} label="A shared drive for each class in Blackbaud this year" /></Full>
        {text("drive_name", "Drive name", "{course} {code} {identifier} {year} {teacher}", "{course} {identifier} {year}")}
        <Labelled label="Students can" hint="Teachers manage their class's drive. Members are added here, never taken off.">{(id) =>
          <Select id={id} value={f.drive_student_role || "writer"} onChange={up("drive_student_role")} options={Object.entries(d.drive_roles) as [string, string][]} />}</Labelled>
      </FieldGroup>
      <FieldGroup title="Leavers' Drive files">
        {text("handover_to", "Hand leavers' Drive files to", "After their grace days, a leaver's Drive files go to this account (an archive account, say). Empty: not handed on here (Data retention can do it later).", "archive@yourschool.org")}
        <Full className="lc-checks">
          {(["staff", "student"] as const).map((k) => <Check key={k} checked={(f.handover_kinds || []).includes(k)}
            onChange={(v) => setF((x: any) => ({ ...x, handover_kinds: v ? [...(x.handover_kinds || []), k] : (x.handover_kinds || []).filter((y: string) => y !== k) }))}>{k === "staff" ? "Staff" : "Students"}</Check>)}
        </Full>
      </FieldGroup>
      <FieldGroup title="Door access in UniFi Access">
        <Full><Switch checked={!!f.unifi_on} onChange={up("unifi_on")} label="Keep UniFi Access's users in step (instead of the door-access list)" /></Full>
        {text("unifi_url", "UniFi Access's address", "Where Insights reaches the console's API (port 12445), from outside the school: a Cloudflare Tunnel to it, say.", "https://doors.yourschool.org")}
        <Labelled label={`UniFi Access API token${d.unifi_key ? " (saved; paste to replace)" : ""}`} hint="UniFi Access → Settings → General → Advanced → API Token, with permission to view and edit users.">{(id) =>
          <TextInput id={id} type="password" value={f.unifi_key} onChange={up("unifi_key")} autoComplete="off" />}</Labelled>
        {text("unifi_staff_policies", "Staff's access policies (IDs)", "Given to each new staff member's door access user.")}
        {text("unifi_student_policies", "Students' access policies (IDs)")}
        <Full className="lc-checks">
          {(["staff", "student"] as const).map((k) => <Check key={k} checked={(f.unifi_kinds || []).includes(k)}
            onChange={(v) => setF((x: any) => ({ ...x, unifi_kinds: v ? [...(x.unifi_kinds || []), k] : (x.unifi_kinds || []).filter((y: string) => y !== k) }))}>{k === "staff" ? "Staff get door access" : "Students get door access"}</Check>)}
        </Full>
      </FieldGroup>
      <FieldGroup title="Done automatically by the accounts job">
        {Object.entries(d.auto).map(([k, label]) => <Check key={k} checked={!!f.automatic?.[k]} onChange={(v) => setF((x: any) => ({ ...x, automatic: { ...x.automatic, [k]: v } }))}>{label as string}</Check>)}
        <Full><Labelled label="Most accounts suspended automatically in one night" hint="More than this waits for a person. Nothing is done automatically if the school's records suddenly list far fewer people.">{(id) => <NumberInput id={id} min={0} max={200} value={f.max_auto_suspend} onChange={up("max_auto_suspend")} />}</Labelled></Full>
      </FieldGroup>
      <details className="lc-how"><summary>Setting up Google</summary>
        <ol>
          <li>In the Google Admin console: Security → Access and data control → API controls → <strong>Manage domain-wide delegation</strong>, then edit Insights' entry (the one the accounts check uses).</li>
          <li>Add these scopes to it: {d.scopes.map((s: string) => <code key={s}>{s}</code>)}</li>
          <li>The admin named above must be allowed to make, suspend and move users and change group members.</li>
          <li>Changes nobody makes by hand need the accounts job: <Link to="/settings/admins">Settings</Link> → Setup check shows whether it ran.</li>
        </ol></details>
      <p><Button busy={busy} onClick={save}>Save</Button></p>
    </Sheet>
  );
}

