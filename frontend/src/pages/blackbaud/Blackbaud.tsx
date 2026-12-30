// Blackbaud: the setup guide, Courses & rosters (Canvas checked against
// Blackbaud, changed only where someone ticks a change), End of term, and
// recording planned absences in Blackbaud's attendance. As the classic
// page (blackbaud.js); its styles are copied into blackbaud-classic.css.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { api } from "../../lib/api";
import { remember } from "../../shell/Find";
import { Button, Loading, Notice, PageHead, Progress, SearchBox, Select, Sheet, TextInput, plural } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { Review, Steps, useStep } from "../../ui/steps";
import { DataTable } from "../../ui/table";
import { toast } from "../../ui/toast";
import "./blackbaud-classic.css";
import "./blackbaud.css";
import { appName } from "../../lib/boot";
import { undone } from "../../lib/surprise";

const OVERVIEW = "/api/blackbaud";
const KINDS: Record<string, string> = {
  account: "Canvas account", link: "Link", course: "New course", section: "New section", rename_course: "Rename",
  rename_section: "Rename", teacher: "Teacher", enroll: "Add student", reactivate: "Switch back on", drop: "Make inactive",
  blueprint: "Blueprint", copy: "Copy last year", sync: "Sync blueprint",
};
const when = (iso?: string) => (iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "");
const day = (iso?: string) => (iso ? new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "");
const LinkOut = ({ href, children }: { href: string; children: React.ReactNode }) => <a href={href} target="_blank" rel="noopener">{children}</a>;
const err = (e: unknown) => toast((e as Error).message, { kind: "error" });
async function copy(text: string) {
  try { await navigator.clipboard.writeText(text); toast("Copied."); } catch { toast("Couldn't copy. Select the text and copy it instead.", { kind: "error" }); }
}

function CopyRow({ what, value }: { what: string; value?: string }) {
  return <div className="copy-row"><span className="what">{what}</span><code>{value || "(not set yet)"}</code>{value ? <Button variant="quiet" size="small" onClick={() => copy(value)}>Copy</Button> : null}</div>;
}

export default function Blackbaud() {
  const q = useQuery<any>({ queryKey: [OVERVIEW] });
  const { tab } = useParams();
  const loc = useLocation();
  const nav = useNavigate();
  const [year, setYear] = useState("");
  useEffect(() => { remember("Blackbaud"); }, []);
  // Links from before: /blackbaud#term.
  useEffect(() => { const h = loc.hash.slice(1); if (["rosters", "term", "attendance", "setup"].includes(h)) nav(`/blackbaud/${h}`, { replace: true }); }, [loc.hash, nav]);
  if (q.isPending) return <><PageHead title="Blackbaud" /><Loading /></>;
  if (q.error) return <><PageHead title="Blackbaud" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const D = q.data;
  const y = year || D.year;
  const items: [string, string][] = [];
  if (D.can_run) items.push(["rosters", "Courses & rosters"], ["term", "End of term"]);
  if (D.can_record) items.push(["attendance", "Attendance"]);
  if (D.can_run || D.admin) items.push(["setup", "Setup"]);
  let cur = tab || "";
  if (["rosters", "term"].includes(cur) && !D.can_run) cur = D.can_record ? "attendance" : "setup";
  else if (cur === "attendance" && !D.can_record) cur = "rosters";
  else if (!["rosters", "term", "attendance", "setup"].includes(cur)) cur = !D.connection && (D.can_run || D.admin) ? "setup" : D.can_run ? "rosters" : "attendance";
  const title = { setup: "Connect Blackbaud", attendance: "Record planned absences", term: "End of term", rosters: "Courses & rosters" }[cur]!;
  document.title = `${title} · ${appName()}`;
  return (
    <div className="bb-page">
      <PageHead kicker="Blackbaud" title={title} />
      {items.length > 1 ? <nav className="u-tabs" aria-label="Blackbaud">{items.map(([k, t]) => <Link key={k} to={`/blackbaud/${k}`} aria-current={k === cur ? "page" : undefined}>{t}</Link>)}</nav> : null}
      <div className="bb-body">
        {cur === "setup" ? <Setup D={D} year={y} setYear={setYear} /> : cur === "attendance" ? <Attendance /> : cur === "term" ? <Term /> : <Rosters D={D} year={y} setYear={setYear} />}
      </div>
      <p className="u-fine bb-foot">Insights reads Blackbaud with an account made for it, and changes Canvas only where someone ticks a change and applies it, with their own Canvas sign-in. It changes nothing in Blackbaud unless an Insights admin turns on recording planned absences in its attendance; then each record is sent by the person who records it, with their own Blackbaud sign-in. Nothing runs on a schedule.</p>
    </div>
  );
}

function useReload() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: [OVERVIEW] });
}

async function openSignin(purpose: string) {
  try {
    const out = await api<any>("/api/blackbaud/link", { purpose });
    window.open(out.url, "_blank", "noopener");
    toast("Blackbaud's sign-in opened in a new tab. When it says you're done, come back and choose Check again.");
  } catch (e) { err(e); }
}

// --- End of term ----------------------------------------------------------------------

function Term() {
  const confirm = useConfirm();
  const [, go] = useStep("term");
  const [term, setTerm] = useState<any>(null);
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState("");
  const [prog, setProg] = useState<[number, number] | null>(null);
  const applied = term?.applied || {};
  const live = (id: string) => !(applied[id]?.ok && !applied[id]?.undone);
  const all = term ? [...term.ended, ...term.starting] : [];
  const chosen = all.filter((r: any) => ticked.has(r.id));
  const pending = chosen.filter((r: any) => live(r.id));
  const made = chosen.filter((r: any) => applied[r.id]);
  const check = async () => {
    setBusy("check");
    try { const t = await api<any>("/api/term-end/check", {}); setTerm(t); setTicked(new Set([...t.ended, ...t.starting].filter((r: any) => r.default).map((r: any) => r.id))); go("choose"); }
    catch (e) { err(e); } finally { setBusy(""); }
  };
  const result = (r: any) => { const a = applied[r.id]; return a ? <span className={`result ${a.ok ? "ok" : "fail"}`}>{a.undone ? "  ↺ undone" : a.ok ? "  ✓ done" : `  ✕ ${a.message}`}</span> : null; };
  const what = (r: any) => <span>{r.label}<span className="u-muted"> {[r.term, r.teachers.join(", ") || "no teacher", r.kind === "close" ? plural(r.students, "student") : r.starts ? `starts ${r.starts}` : ""].filter(Boolean).join(", ")}</span>{result(r)}</span>;
  const kindTag = (r: any) => <span className={`kind k-${r.kind === "close" ? "drop" : r.kind === "publish" ? "course" : "teacher"}`}>{r.kind === "close" ? "Close" : r.kind === "publish" ? "Publish" : "Check"}</span>;
  const row = (r: any) => {
    const can = r.kind === "close" || r.kind === "publish";
    return (
      <li key={r.id}><label>
        {can ? <input type="checkbox" checked={ticked.has(r.id)} disabled={!live(r.id)} aria-label={`Tick: ${r.label}`} onChange={(e) => { const s = new Set(ticked); e.target.checked ? s.add(r.id) : s.delete(r.id); setTicked(s); }} />
          : <span className="no-box" aria-hidden="true" />}
        {kindTag(r)}{what(r)}
      </label></li>
    );
  };
  const apply = async () => {
    const ids = pending.map((r: any) => r.id);
    setBusy("apply");
    try {
      let out: any;
      do { out = await api<any>(`/api/term-end/runs/${term.id}/apply`, { ids }); setTerm((t: any) => ({ ...t, applied: out.applied })); setProg([ids.filter((i) => out.applied[i]).length, ids.length]); } while (out.left > 0);
      toast("Done in Canvas.");
    } catch (e) { err(e); } finally { setBusy(""); setProg(null); }
  };
  const closes = pending.filter((r: any) => r.kind === "close").length;
  return (
    <Steps id="term" label="End of term"
      steps={[
        { key: "check", title: "Check Canvas", ready: term ? true : "Check Canvas first.", body: <div className="u-stack">
          <p>Two checks in Canvas: courses that have ended but students can still use, and next term's courses that aren't ready. Nothing changes until the last step; each change can be undone.</p>
          <p className="hint">Courses are never concluded here: in Canvas that concludes every enrollment, and unconcluding doesn't bring them back. Closing keeps students' read-only access, as at the end of a term.</p>
          <div><Button variant="primary" busy={busy === "check" && "Checking every course…"} onClick={check}>{term ? "Check again" : "Check Canvas"}</Button></div>
          {term ? <p className="u-muted u-small">Checked: {plural(term.ended.length, "course")} ended but still open, {plural(term.starting.length, "course")} next term not ready.</p> : null}
        </div> },
        { key: "choose", title: "Choose the changes", ready: pending.length || made.length ? true : "Tick at least one change.", body: term ? <div className="u-stack">
          <Sheet title={`Ended, still open to students (${term.ended.length})`} hint={`Courses in ${term.terms.current.join(", ") || "the current term"} whose own end date has passed, but that Canvas still lets students use, because they don't keep to their dates. Closing turns on “Students can only participate between these dates”.`}>
            {term.ended.length ? <ul className="plan-rows">{term.ended.map(row)}</ul> : <Notice tone="ok">Every course whose end date has passed keeps to it.</Notice>}
          </Sheet>
          <Sheet title={`Next term, not ready (${term.starting.length})`} hint="Publishing is the one change made here. No teacher or students, or nothing in it yet: use Courses & rosters (compare with Blackbaud, copy last year's course, blueprints).">
            {term.starting.length ? <ul className="plan-rows">{term.starting.map(row)}</ul>
              : <Notice tone="ok">{term.terms.soon.length ? `Every course in ${term.terms.soon.join(", ")} is published, with a teacher, students and something in it.` : "No term starts in the next three months."}</Notice>}
          </Sheet>
        </div> : null },
        { key: "make", title: made.length && !pending.length ? "Changes made" : "Check and make the changes", body: <div className="u-stack">
          {pending.length ? <Review items={[["Close (students keep read-only access)", closes], ["Publish", pending.length - closes]]} note="Made in Canvas with your sign-in. Each can be undone afterwards." /> : null}
          <ul className="plan-rows bb-made">{chosen.map((r: any) => <li key={r.id}><label><span className="no-box" aria-hidden="true" />{kindTag(r)}{what(r)}</label></li>)}</ul>
          {prog ? <Progress value={prog[0]} max={prog[1]} label={`${prog[0]} of ${prog[1]} made`} /> : null}
        </div> },
      ]}
      finish={<>
        {Object.values<any>(applied).some((a) => a.ok && !a.undone) ? <Button variant="quiet" busy={busy === "undo" && "Undoing…"} onClick={async () => {
          if (!(await confirm({ title: "Undo the changes made from this check?", body: "Each course goes back as it was.", yes: "Undo them", no: "Keep them" }))) return;
          setBusy("undo");
          try { const out = await api<any>(`/api/term-end/runs/${term.id}/undo`, {}); setTerm((t: any) => ({ ...t, applied: out.applied })); toast(out.failed ? `${plural(out.failed, "change")} couldn't be undone: see the list.` : undone(), { kind: out.failed ? "error" : undefined }); }
          catch (e) { err(e); } finally { setBusy(""); }
        }}>Undo these changes</Button> : null}
        {pending.length ? <Button variant="primary" busy={busy === "apply" && "Making changes…"} onClick={apply}>Make {plural(pending.length, "change")} in Canvas</Button>
          : <Button onClick={() => { setTerm(null); go("check"); }}>Start a new check</Button>}
      </>} />
  );
}

// --- Setup: the guide ---------------------------------------------------------------------

const STATE: Record<string, string> = { ok: "Done", warn: "Needs a look", todo: "Next", wait: "Not yet", off: "Off" };
function Step({ state, title, children }: { state: string; title: string; children: React.ReactNode }) {
  return <li className={`st-${state}`}><div><h2>{title}</h2><p className="step-state">{STATE[state] || ""}</p>{children}</div></li>;
}

function Setup({ D, year, setYear }: { D: any; year: string; setYear: (y: string) => void }) {
  const reload = useReload();
  const confirm = useConfirm();
  const [checking, setChecking] = useState(false);
  const [check, setCheck] = useState<any>(null);
  const s = D.setup, conn = D.connection, ready = D.ready;
  const roleNames = (conn?.roles || []).map((x: string) => x.toLowerCase());
  const missingRoles = conn ? D.roles.read.filter((r: any) => !roleNames.includes(r.name.toLowerCase())) : [];
  const firstOpen = !ready ? 1 : !conn ? 6 : 8;
  const st = (n: number, done: boolean) => (done ? "ok" : n === firstOpen ? "todo" : "wait");
  const access = check?.check || D.access_check;
  const icon: Record<string, string> = { ok: "✓", warn: "!", fail: "✕" };
  const attOn = !!D.config.record_attendance;
  return (
    <>
      <p className="u-lede">Ten steps, most of them once. Steps 1–5 happen in Blackbaud and Google Cloud; Insights shows what to copy at each one.</p>
      <ol className="guide">
        <Step state={st(1, ready)} title="Register Insights with Blackbaud">
          <p>Someone at the school with a Blackbaud ID signs in at <LinkOut href="https://developer.blackbaud.com/apps">SKY Developer, My applications</LinkOut>, chooses <strong>Add</strong>, and fills in:</p>
          <CopyRow what="Application name" value="Insights for Canvas" />
          <CopyRow what="Website URL" value={s.tool_url} />
          <CopyRow what="Redirect URI" value={s.redirect_url} />
          <p className="hint">The redirect URI must match exactly. Save, then keep the page open: step 3 needs the Application ID and the Application secret (Show).</p>
        </Step>
        <Step state={st(2, ready)} title="Get a SKY API subscription key">
          <p>Still in SKY Developer, open your profile, then <LinkOut href="https://developer.blackbaud.com/subscriptions">My subscriptions</LinkOut>. Subscribe to <strong>SKY API Standard Edition</strong> if it isn't listed, then copy its <strong>Primary key</strong>.</p>
          <p className="hint">The standard edition allows 25,000 calls a day. A full compare at a small school uses a few hundred.</p>
        </Step>
        <Step state={st(3, ready)} title="Give Insights the three values">
          {ready ? <Notice tone="ok">Insights has the Application ID, the secret and the subscription key.</Notice>
            : <p>Whoever deployed Insights opens Google Cloud Shell in the Insights folder and runs the command below. It asks for the three values, keeps the secret and the key in Secret Manager, and redeploys.</p>}
          <CopyRow what="In Cloud Shell" value="python3 scripts/setup.py blackbaud" />
          {ready ? null : <p className="hint">By hand instead: BLACKBAUD_CLIENT_ID in deploy/env.yaml, and BLACKBAUD_CLIENT_SECRET and BLACKBAUD_SUBSCRIPTION_KEY as secrets (docs/BLACKBAUD.md). Reload this page after the redeploy.</p>}
        </Step>
        <Step state={conn ? "ok" : ready ? "warn" : "wait"} title="Allow the application in your school's Blackbaud">
          <p>A Blackbaud <strong>Marketplace admin</strong> at the school goes to <LinkOut href="https://app.blackbaud.com/marketplace/manage">Marketplace, Manage</LinkOut>, chooses <strong>Connect app</strong>, pastes the Application ID, and connects it.</p>
          <CopyRow what="Application ID" value={s.application_id} />
          <p className="hint">Without this, step 6 ends on a Blackbaud page saying the application isn't allowed.</p>
        </Step>
        <Step state={conn && !missingRoles.length ? "ok" : conn || ready ? "warn" : "wait"} title="Make an account in Blackbaud for Insights">
          <p>A platform manager adds a user in Education Management just for Insights (for example “Insights Integration”), signed in with its own Blackbaud ID email that a person at the school can open. Nobody uses it day to day: Insights reads Blackbaud as this account. Give it only these roles:</p>
          <ul className="roles">{D.roles.read.map((r: any) => <li key={r.name}><strong>{r.name}</strong>: {r.why}{" "}
            {conn ? (roleNames.includes(r.name.toLowerCase()) ? <span className="have">✓ has it</span> : <span className="missing">missing</span>) : null}</li>)}</ul>
          <p className="hint">Insights only ever reads with this account; it can't send anything else (the code allows GET requests only). The people who record attendance use their own accounts with the Attendance Manager role.</p>
        </Step>
        <Step state={st(6, !!conn)} title="Connect">
          {conn ? <div>
            <Notice tone="ok">Connected as {conn.user?.name || "?"}{conn.environment ? ` (${conn.environment})` : ""} by {conn.connected_by || "?"}, {when(conn.connected_at)}.</Notice>
            {conn.refresh_expires_at ? <p className="hint">The connection renews itself whenever Insights uses it, and lapses on {day(conn.refresh_expires_at)} if it's never used before then.</p> : null}
            {missingRoles.length ? <Notice tone="error">This account doesn't have {missingRoles.map((r: any) => r.name).join(" or ")} yet. Add the role, then connect again.</Notice> : null}
          </div> : <p>An Insights admin chooses <strong>Connect Blackbaud</strong> and, in the tab that opens, signs in to Blackbaud <strong>as the account from step 5</strong> (sign out of your own Blackbaud first, or use a private window) and allows access.</p>}
          {D.admin ? <div className="copy-row">
            <Button variant={conn ? "default" : "primary"} disabled={!ready} onClick={() => openSignin("connect")}>{conn ? "Connect again" : "Connect Blackbaud"}</Button>
            <Button variant="quiet" onClick={() => reload()}>Check again</Button>
            {conn ? <Button variant="danger" onClick={async () => {
              if (!(await confirm({ title: "Disconnect Blackbaud?", body: "Courses & rosters and attendance stop until someone connects again.", yes: "Disconnect", no: "Stay connected", danger: true }))) return;
              try { await api("/api/blackbaud/disconnect", {}); await reload(); toast("Disconnected."); } catch (e) { err(e); }
            }}>Disconnect</Button> : null}
          </div> : <p className="hint">Only Insights admins connect Blackbaud.</p>}
        </Step>
        <Step state={!conn ? "wait" : !access ? "todo" : access.ok ? "ok" : "warn"} title="Check what Insights can read">
          <p>Tries each read Insights needs, once, and says what to do about any that fail. Nothing is changed anywhere.</p>
          {D.access_check && !check ? <p className="u-muted u-small">Last checked {when(D.access_check.at)} by {D.access_check.by}{D.access_check.ok ? ": everything needed worked." : ": something needed failed. Check again after fixing it."}</p> : null}
          <div className="copy-row"><Button busy={checking && "Checking…"} onClick={async () => {
            setChecking(true);
            try { setCheck(await api<any>("/api/blackbaud/check", { year })); } catch (e) { err(e); } finally { setChecking(false); }
          }}>Check access</Button></div>
          {check ? <ul className="plain check-lines">{check.lines.map((l: any, i: number) => <li key={i} className={`check-line st-${l.status}`}>
            <span className="check-icon" aria-hidden="true">{icon[l.status] || ""}</span>
            <div><strong>{l.label}</strong>{l.detail ? <p className="check-detail">{l.detail}</p> : null}{l.status !== "ok" && l.fix ? <p className="hint">{l.fix}</p> : null}</div>
          </li>)}</ul> : null}
        </Step>
        <Step state={conn && (D.config.terms || {})[year] ? "ok" : conn ? "todo" : "wait"} title="Your school's choices">
          {conn ? <Choices key={year} D={D} year={year} setYear={setYear} /> : <p className="u-muted">Once Blackbaud is connected: which school levels to bring in, which Canvas term each Blackbaud term goes in, and how new courses and sections are named.</p>}
        </Step>
        <Step state={s.canvas_scopes.length ? "warn" : "ok"} title="Canvas permissions">
          <p>Courses & rosters makes its changes in Canvas as the person who applies them, so they need a Canvas admin role. Name them on Settings, Courses & rosters.</p>
          {s.scopes_enforced && s.canvas_scopes.length ? <div>
            <p>Your Canvas API key limits what Insights may do. In Canvas, Admin, Developer Keys, edit Insights' API key and tick these too, then add them to API_SCOPES in deploy/env.yaml and redeploy:</p>
            <ul>{s.canvas_scopes.map((x: string) => <li key={x}><code>{x}</code></li>)}</ul>
            <CopyRow what="All of them" value={s.canvas_scopes.join(" ")} />
          </div> : <Notice tone="ok">{s.scopes_enforced ? "The API key already allows everything Courses & rosters does." : "The API key doesn't limit scopes, so nothing to add."}</Notice>}
        </Step>
        <Step state={!attOn ? "off" : D.config.excuse_type_id ? "ok" : "todo"} title="Recording attendance in Blackbaud (optional)">
          {attOn ? <p>On. The people who see every planned absence (Settings, Requests) and Insights admins can record a planned absence in Blackbaud's attendance, one at a time, from the Attendance tab, after seeing exactly what will be sent. Each needs the Attendance Manager role on their own Blackbaud account.</p>
            : <p>Insights never records attendance in Blackbaud. Planned absences stay in Insights for teachers to plan around, and families report absences to Blackbaud the usual way.</p>}
          {D.admin ? <div className="copy-row"><Button onClick={async () => {
            if (!attOn && !(await confirm({ title: "Let people record planned absences in Blackbaud's attendance?", body: "Each record is still sent one at a time, by a person, after they see exactly what will be sent.", yes: "Turn it on", no: "Leave it off" }))) return;
            try { await api("/api/blackbaud/attendance-switch", { on: !attOn }); await reload(); toast(attOn ? "Turned off." : "Turned on."); } catch (e) { err(e); }
          }}>{attOn ? "Turn it off" : "Turn it on"}</Button></div> : <p className="hint">Only Insights admins turn this on or off.</p>}
        </Step>
      </ol>
      {D.connection && D.can_run ? <p><Link className="u-btn primary" to="/blackbaud/rosters">Go to Courses &amp; rosters</Link></p> : null}
    </>
  );
}

// The school's choices (step 8).
// Next year's Canvas terms, made from Blackbaud's (names and dates) by the person, then chosen above.
function MakeTerms({ year, ch, mapping, onMade }: { year: string; ch: any; mapping: Record<string, number>; onMade: (m: Record<string, number>) => void }) {
  const confirm = useConfirm();
  const dates: Record<string, { begin: string; end: string }> = ch.term_dates || {};
  const inCanvas = new Set((ch.canvas_terms || []).map((t: any) => String(t.name).trim().toLowerCase()));
  const missing = Object.keys(dates).filter((n) => !mapping[n] && !inCanvas.has(`${year} ${n}`.toLowerCase()) && dates[n].begin && dates[n].end);
  const [pick, setPick] = useState<string[]>(() => missing.includes("Full year") ? ["Full year"] : missing.slice(0, 1));
  const [busy, setBusy] = useState(false);
  if (!missing.length) return null;
  const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
  return (
    <div className="bb-make-terms">
      <h4 className="sub-h">Terms Canvas doesn't have yet</h4>
      <p className="hint">Insights can make them in Canvas from Blackbaud's names and dates, as you, and choose them above. A semester can also stay in Full year's term.</p>
      <ul className="plain">{missing.map((n) => <li key={n}><label className="check"><input type="checkbox" checked={pick.includes(n)}
        onChange={(e) => setPick(e.target.checked ? [...pick, n] : pick.filter((x) => x !== n))} /> {year} {n} <span className="u-muted">({day(dates[n].begin)} to {day(dates[n].end)})</span></label></li>)}</ul>
      <Button disabled={!pick.length} busy={busy && "Making…"} onClick={async () => {
        if (!(await confirm({ title: `Make ${pick.length === 1 ? "this term" : `these ${pick.length} terms`} in Canvas?`,
          body: `${pick.map((n) => `${year} ${n}`).join(", ")}. Canvas keeps them; you can rename or delete them in Canvas (Admin, Terms).`, yes: "Make them", no: "Not now" }))) return;
        setBusy(true);
        try {
          const r = await api<any>("/api/blackbaud/terms", { year, names: pick, confirm: true });
          onMade({ ...((r.config.terms || {})[year] || {}) });
          toast(r.made.length ? `Made ${r.made.join(", ")}.` : "Canvas already had them; they're chosen above.");
        } catch (e) { err(e); } finally { setBusy(false); }
      }}>{pick.length === 1 ? "Make the term in Canvas" : `Make ${pick.length || ""} terms in Canvas`.replace("  ", " ")}</Button>
    </div>
  );
}

function Choices({ D, year, setYear }: { D: any; year: string; setYear: (y: string) => void }) {
  const reload = useReload();
  const q = useQuery<any>({ queryKey: [`/api/blackbaud/choices?year=${encodeURIComponent(year)}`] });
  const [cfg, setCfg] = useState<any>(() => ({ ...JSON.parse(JSON.stringify(D.config)), blueprints: (D.config.blueprints || []).slice() }));
  const [mapping, setMapping] = useState<Record<string, number>>(() => ({ ...((D.config.terms || {})[year] || {}) }));
  const [yearText, setYearText] = useState(year);
  const [saving, setSaving] = useState(false);
  if (q.isPending) return <Loading label="Reading Blackbaud and Canvas…" />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const ch = q.data;
  const set = (patch: any) => setCfg({ ...cfg, ...patch });
  const fill = (p: string, v: Record<string, string>) => (p || "").replace(/\{(\w+)\}/g, (_m, k) => v[k] || "").replace(/\(\s*\)/g, "").replace(/\s+/g, " ").trim();
  const v = { course: "Algebra 1", code: "ALG1", label: "Block 2", block: "Block 2", identifier: "ALG1-2", term: "Full year", teacher: "Ana Ruiz", year };
  const text = (key: string, label: string, hint: string, extra: { type?: string; placeholder?: string } = {}) => (
    <div className="field"><label htmlFor={`bb-${key}`}>{label}</label>
      <input id={`bb-${key}`} type={extra.type || "text"} min={extra.type === "number" ? 0 : undefined} placeholder={extra.placeholder} value={cfg[key] ?? ""}
        onChange={(e) => set({ [key]: extra.type === "number" ? Number(e.target.value || 0) : e.target.value })} />
      <p className="hint">{hint}</p></div>
  );
  const bps: any[] = ch.blueprints || [];
  return (
    <div>
      {ch.errors.length ? <Notice tone="error">{ch.errors.join(" ")}</Notice> : null}
      <div className="bb-choices">
        <div className="field"><label htmlFor="bb-year">School year</label>
          <input id="bb-year" type="text" size={7} value={yearText} onChange={(e) => setYearText(e.target.value)} onBlur={() => { if (yearText.trim() && yearText.trim() !== year) setYear(yearText.trim()); }}
            onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
          <p className="hint">Blackbaud calls it {ch.blackbaud_year || "…"}. Terms are chosen per year.</p></div>
        <div className="field"><label htmlFor="bb-sid">Canvas's SIS user IDs are</label>
          <select id="bb-sid" value={cfg.student_id || ""} onChange={(e) => set({ student_id: e.target.value })}>
            {[["", "Work it out at the first compare"], ["user_id", "Blackbaud user IDs"], ["host_id", "Blackbaud host IDs"], ["student_id", "Blackbaud student IDs"]].map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select>
          <p className="hint">Which Blackbaud ID your Canvas SIS user IDs hold. If you're not sure, the first compare works it out.</p></div>
      </div>
      <h3 className="sub-h">School levels to bring into Canvas</h3>
      <div className="levels">{ch.levels.length ? ch.levels.map((lv: any) => <label key={lv.id}><input type="checkbox" checked={cfg.levels.includes(lv.id)}
        onChange={(e) => set({ levels: e.target.checked ? [...cfg.levels, lv.id] : cfg.levels.filter((x: any) => x !== lv.id) })} />{lv.name}</label>) : <span className="u-muted">No school levels read.</span>}</div>
      <p className="hint">None ticked means every level.</p>
      <h3 className="sub-h">Which Canvas term each Blackbaud term goes in ({year})</h3>
      {ch.canvas_terms.length ? <table className="term-map"><tbody>{(ch.blackbaud_terms || []).map((name: string) => <tr key={name}><th scope="row">{name}</th><td>
        <select aria-label={`Canvas term for ${name}`} value={mapping[name] ? String(mapping[name]) : ""} onChange={(e) => { const m = { ...mapping }; if (e.target.value) m[name] = Number(e.target.value); else delete m[name]; setMapping(m); }}>
          <option value="">{name === "Full year" ? "Choose…" : "Same as Full year"}</option>
          {ch.canvas_terms.map((t: any) => <option key={t.id} value={String(t.id)}>{t.name}{t.start ? ` (${t.start})` : ""}</option>)}
        </select></td></tr>)}</tbody></table>
        : <Notice tone="error">No Canvas terms read. Courses & rosters reads Canvas as you, which needs a Canvas admin role.</Notice>}
      <p className="hint">Full year is for classes that run more than one term. A one-term class goes in its term's Canvas term, or Full year's if you leave it.</p>
      <MakeTerms year={year} ch={ch} mapping={mapping} onMade={(m) => { setMapping(m); q.refetch(); }} />
      <h3 className="sub-h">Names for new courses and sections</h3>
      <div className="bb-choices">
        {text("course_name", "Course name", "{course} {code} {term} {year}")}
        {text("course_code", "Course code", "{code} {course} {year}")}
        {text("section_name", "Section name", "{course} {label} (the block, or Blackbaud's section identifier) {block} {identifier} {teacher}")}
        {text("skip", "Courses never brought into Canvas", "A pattern on the course code or name, e.g. ^(ADV|STUDY)", { placeholder: "e.g. Advisory|Study hall" })}
        {text("account_id", "Canvas account for new courses", "Its number in Canvas (Admin, the account's address). 0 for the main account.", { type: "number" })}
      </div>
      <p className="hint">For example: course “{fill(cfg.course_name, v)}” ({fill(cfg.course_code, v)}), section “{fill(cfg.section_name, v)}”.</p>
      <h3 className="sub-h">Getting new courses ready for teachers</h3>
      <p className="hint">Each is offered as a change to tick when a course is created, never done on its own.</p>
      <p className="field-label">Blueprints: courses whose code or name matches get linked to that blueprint</p>
      {bps.length ? <>
        <ul className="plain bp-rows">{cfg.blueprints.map((b: any, i: number) => <li key={i} className="bp-row">
          <input type="text" value={b.pattern} placeholder="e.g. ^CHEM or Algebra" aria-label="Courses for this blueprint" onChange={(e) => set({ blueprints: cfg.blueprints.map((x: any, j: number) => (j === i ? { ...x, pattern: e.target.value } : x)) })} />
          <span className="u-muted">use</span>
          <select aria-label="Blueprint" value={String(b.course_id)} onChange={(e) => { const id = Number(e.target.value); set({ blueprints: cfg.blueprints.map((x: any, j: number) => (j === i ? { ...x, course_id: id, name: bps.find((p) => p.id === id)?.name || "" } : x)) }); }}>
            {bps.map((x) => <option key={x.id} value={String(x.id)}>{x.name}{x.code ? ` (${x.code})` : ""}</option>)}</select>
          <Button variant="quiet" onClick={() => set({ blueprints: cfg.blueprints.filter((_x: any, j: number) => j !== i) })}>Remove</Button>
        </li>)}</ul>
        <Button variant="quiet" onClick={() => set({ blueprints: [...cfg.blueprints, { pattern: "", course_id: bps[0].id, name: bps[0].name }] })}>Add a blueprint</Button>
      </> : <p className="u-muted">Canvas has no blueprint courses in this account yet.</p>}
      <label className="check"><input type="checkbox" checked={!!cfg.copy_last_year} onChange={(e) => set({ copy_last_year: e.target.checked })} /> A new course without a blueprint can start with last year's course of the same code (copied from the newest one Canvas has)</label>
      <label className="check"><input type="checkbox" checked={!!cfg.course_dates} onChange={(e) => set({ course_dates: e.target.checked })} /> One-term courses open and close with their Blackbaud term's dates</label>
      <h3 className="sub-h">Students with no Canvas account</h3>
      <label className="check"><input type="checkbox" checked={!!cfg.new_accounts} onChange={(e) => set({ new_accounts: e.target.checked })} /> Offer to create their Canvas accounts (login: their school email; SIS ID: their Blackbaud student ID)</label>
      {text("auth_provider", "Their login method", "Canvas's authentication provider ID (Admin, Authentication), e.g. google. Empty: Canvas's default.")}
      <div className="form-foot"><Button variant="primary" busy={saving && "Saving…"} onClick={async () => {
        setSaving(true);
        try {
          await api("/api/blackbaud/config", { changes: { levels: cfg.levels, terms: { [year]: mapping }, course_name: cfg.course_name, course_code: cfg.course_code, section_name: cfg.section_name,
            skip: cfg.skip, account_id: cfg.account_id, new_accounts: cfg.new_accounts, auth_provider: cfg.auth_provider, student_id: cfg.student_id,
            blueprints: cfg.blueprints, copy_last_year: cfg.copy_last_year, course_dates: cfg.course_dates } });
          await reload(); toast("Saved.");
        } catch (e) { err(e); } finally { setSaving(false); }
      }}>Save choices</Button></div>
    </div>
  );
}

// --- Courses & rosters -----------------------------------------------------------------------

function Rosters({ D, year, setYear }: { D: any; year: string; setYear: (y: string) => void }) {
  const reload = useReload();
  const confirm = useConfirm();
  const [, go] = useStep("rosters");
  const [plan, setPlanRaw] = useState<any>(null);
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [yearText, setYearText] = useState(year);
  const [busy, setBusy] = useState("");
  const [prog, setProg] = useState<[number, number] | null>(null);
  if (!D.connection) return <Sheet title="Connect Blackbaud first"><p>Courses & rosters reads Blackbaud's classes through the school's connection.</p><Link className="u-btn primary" to="/blackbaud/setup">Open the setup guide</Link></Sheet>;
  const w = D.watch || {};
  // A new compare starts with the usual ticks; an earlier one opens with none, so nothing is made twice by accident.
  const open = (p: any) => { setPlanRaw(p); setTicked(new Set(p.fresh ? p.rows.filter((r: any) => r.default).map((r: any) => r.id) : [])); go("choose"); };
  const compare = async () => {
    const y = yearText.trim();
    setYear(y); setBusy("compare");
    try { open({ ...(await api<any>("/api/rosters/compare", { year: y })), fresh: true }); await reload(); }
    catch (e) { err(e); } finally { setBusy(""); }
  };
  const applied = plan?.applied || {};
  const pending = plan ? plan.rows.filter((r: any) => ticked.has(r.id) && !applied[r.id]?.ok) : [];
  const madeAny = plan ? plan.rows.some((r: any) => applied[r.id]) : false;
  const apply = async () => {
    const chosen = pending;
    setBusy("apply");
    try {
      let out: any;
      do {
        out = await api<any>(`/api/rosters/runs/${plan.id}/apply`, { rows: chosen.map((r: any) => r.id) });
        setPlanRaw((p: any) => ({ ...p, applied: out.applied }));
        setProg([chosen.filter((r: any) => out.applied[r.id]).length, chosen.length]);
      } while (out.left > 0);
      const made = chosen.filter((r: any) => out.applied[r.id]?.ok).length;
      const failed = chosen.filter((r: any) => out.applied[r.id] && !out.applied[r.id].ok).length;
      toast(`${made} made${failed ? `; ${failed} didn't work (marked ✕, with Canvas's reason).` : "."}`, { kind: failed ? "error" : undefined });
      await reload();
    } catch (e) { err(e); } finally { setBusy(""); setProg(null); }
  };
  const by: Record<string, number> = {};
  pending.forEach((r: any) => { by[KINDS[r.kind]] = (by[KINDS[r.kind]] || 0) + 1; });
  const tells = plan?.id && plan.rows.some((r: any) => (r.kind === "course" || r.kind === "teacher") && applied[r.id]?.ok);
  return (
    <div className="u-stack">
      {w.changed ? <Notice tone="warn">Blackbaud's class rosters for {w.year} changed since the last compare ({plural(w.changed, "section")}). Compare again to see what that means for Canvas.</Notice> : null}
      <Steps id="rosters" label="Courses & rosters"
        steps={[
          { key: "compare", title: "Compare Canvas with Blackbaud", ready: plan ? true : "Compare first, or open an earlier compare.", body: <div className="u-stack">
            <p>Reads the year's classes from Blackbaud and the courses in the Canvas terms chosen on Setup, and lists what's different. Nothing changes in Canvas until the third step.</p>
            <div className="plan-head">
              <label htmlFor="bbYear">School year</label> <TextInput id="bbYear" size={7} className="bb-year" value={yearText} onChange={setYearText} />
              <Button variant="primary" busy={busy === "compare" && "Reading Blackbaud and Canvas…"} onClick={compare}>Compare Canvas with Blackbaud</Button>
            </div>
            {busy === "compare" ? <p className="u-muted" role="status">Reading every class in Blackbaud and every course in the Canvas term. This can take a minute.</p> : null}
            {plan ? <p className="u-muted u-small">Open: the compare of {when(plan.at)} by {plan.by}, {plural(plan.rows.length, "change")} listed.</p> : null}
            {D.runs.length ? <Sheet title="Earlier compares" tone="plain">
              <div className="u-table-wrap"><table className="class-table">
                <thead><tr>{["When", "Year", "By", "Changes listed", "Made", ""].map((t, i) => <th key={i} scope="col">{t || <span className="visually-hidden">Actions</span>}</th>)}</tr></thead>
                <tbody>{D.runs.map((r: any) => <tr key={r.id}>
                  <td>{when(r.at)}</td><td>{r.year}</td><td>{r.by}</td><td>{r.rows}</td><td>{r.applied}{r.failed ? ` (${r.failed} didn't work)` : ""}{r.undone ? ", undone" : ""}</td>
                  <td><Button variant="quiet" size="small" onClick={async () => { try { open({ ...(await api<any>(`/api/rosters/runs/${r.id}`)), id: r.id, fresh: false }); } catch (e) { err(e); } }}>Open</Button>
                    {r.applied && !r.undone ? <Button variant="quiet" size="small" busy={busy === `undo:${r.id}` && "Undoing…"} onClick={async () => {
                      if (!(await confirm({ title: "Undo this run?", body: "Enrollments it added become inactive, ones it made inactive are switched back on, names go back and links are removed. Courses, sections and accounts it created stay in Canvas for you to delete there.", yes: "Undo the run", no: "Keep it", danger: true }))) return;
                      setBusy(`undo:${r.id}`);
                      try { let out: any; do { out = await api<any>(`/api/rosters/runs/${r.id}/undo`, {}); } while (out.left > 0); await reload(); toast("Run undone."); }
                      catch (e) { err(e); } finally { setBusy(""); }
                    }}>Undo</Button> : null}</td>
                </tr>)}</tbody>
              </table></div>
            </Sheet> : null}
          </div> },
          { key: "choose", title: "Choose the changes", ready: pending.length || madeAny ? true : plan && !plan.rows.length ? "Canvas already matches Blackbaud." : "Tick at least one change.",
            body: plan ? <Plan key={`${plan.id}:${plan.at}`} plan={plan} ticked={ticked} setTicked={setTicked} /> : null },
          { key: "make", title: pending.length || !madeAny ? "Check and make the changes" : "Changes made", ready: madeAny ? true : "Make the changes first, or leave Tell teachers for later.",
            action: pending.length ? <Button variant="primary" busy={busy === "apply" && "Making changes…"} onClick={apply}>Make {plural(pending.length, "change")} in Canvas, as you</Button> : null,
            body: plan ? <div className="u-stack">
              {pending.length ? <Review items={Object.entries(by).map(([k, n]) => [k, n] as [string, number])} note="Made with your Canvas sign-in. Each is recorded with this compare and can be undone from Earlier compares." /> : null}
              {prog ? <Progress value={prog[0]} max={prog[1]} label={`${prog[0]} of ${prog[1]} made`} /> : null}
              <MadeList plan={plan} rows={plan.rows.filter((r: any) => ticked.has(r.id) || applied[r.id])} />
            </div> : null },
          { key: "tell", title: "Tell teachers", body: plan ? (tells ? <Tell plan={plan} /> : <p className="u-muted">No teacher has a new course from this compare, so there's no one to tell.</p>) : null },
        ]}
        finish={<Button onClick={() => go("compare")}>Back to the start</Button>} />
          </div>
  );
}

// The changes ticked (or made) in a compare, by class, with what happened to each.
function MadeList({ plan, rows }: { plan: any; rows: any[] }) {
  const applied = plan.applied || {};
  const groups: Record<string, any[]> = {};
  rows.forEach((r: any) => { const g = r.group || (r.kind === "sync" ? "Blueprints" : "Canvas accounts"); (groups[g] = groups[g] || []).push(r); });
  if (!rows.length) return null;
  return (
    <details className="bb-made" open={rows.length <= 30 || undefined}>
      <summary>Every change, by class ({rows.length})</summary>
      {Object.entries(groups).map(([g, rs]) => <div key={g} className="plan-group"><div className="group-head"><h3>{g}</h3></div>
        <ul className="plan-rows">{rs.map((r: any) => { const a = applied[r.id]; return <li key={r.id}><label><span className="no-box" aria-hidden="true" />
          <span className={`kind k-${r.kind}`}>{KINDS[r.kind]}</span><span>{r.label}{a ? <span className={`result ${a.ok ? "ok" : "fail"}`}>{a.ok ? `  ✓ done${a.existed ? " (it was already there)" : ""}` : `  ✕ ${a.message}`}</span> : null}</span>
        </label></li>; })}</ul></div>)}
    </details>
  );
}

const PROBLEM_KINDS: [string, string, RegExp][] = [
  ["match", "Matching", /^Only \d+ of \d+ Blackbaud students matched/],
  ["student", "Students with no Canvas account", /has no Canvas account matching/],
  ["teacher", "Teachers not found in Canvas", /^Teacher .* isn't in Canvas/],
  ["setup", "Setup", /No Canvas term chosen|Couldn't read the blueprint/],
  ["other", "Other", /./],
];

function Plan({ plan, ticked, setTicked }: { plan: any; ticked: Set<string>; setTicked: (s: Set<string>) => void }) {
  const applied = plan.applied || {};
  const done = (r: any) => !!applied[r.id]?.ok;
  const [kind, setKind] = useState("");
  const [q, setQ] = useState("");
  const [state, setState] = useState("");
  const [newOnly, setNewOnly] = useState(false);
  const [folded, setFolded] = useState<Set<string>>(new Set());
  const stateOf = (r: any) => { const a = applied[r.id]; return a ? (a.ok ? "done" : "failed") : ticked.has(r.id) ? "ticked" : "unticked"; };
  const shows = (r: any) => (!kind || r.kind === kind) && (!newOnly || r.new) && (!state || (state === "todo" ? stateOf(r) !== "done" : stateOf(r) === state))
    && (!q || `${r.label} ${r.group || ""} ${r.name || ""}`.toLowerCase().includes(q.toLowerCase()));
  const rows = plan.rows.filter(shows);
  const groupOf = (r: any) => r.group || (r.kind === "sync" ? "Blueprints" : "Canvas accounts");
  const groups: Record<string, any[]> = {};
  rows.forEach((r: any) => { (groups[groupOf(r)] = groups[groupOf(r)] || []).push(r); });
  const pending = plan.rows.filter((r: any) => ticked.has(r.id) && !done(r));
  const hidden = pending.filter((r: any) => !shows(r)).length;
  const counts = plan.counts || {};
  const newCount = plan.rows.filter((r: any) => r.new).length;
  const tick = (ids: string[], on: boolean) => { const s = new Set(ticked); ids.forEach((id) => (on ? s.add(id) : s.delete(id))); setTicked(s); };
  const fold = (g: string, on: boolean) => { const s = new Set(folded); on ? s.add(g) : s.delete(g); setFolded(s); };
  const SID: Record<string, string> = { host_id: "Blackbaud host IDs", user_id: "Blackbaud user IDs", student_id: "Blackbaud student IDs" };
  return (
    <>
      <Sheet title={`What's different (${plan.year}, Blackbaud's ${plan.blackbaud_year})`}>
        <p className="u-muted">Compared {when(plan.at)} by {plan.by}. Students matched on {SID[plan.student_id] || "nothing yet (no Canvas SIS IDs matched)"} in Canvas's SIS IDs; teachers on email.</p>
        {plan.since ? <p className="u-muted u-small">Last compared {when(plan.since.at)} by {plan.since.by}: {newCount ? `${plural(newCount, "change")} ${newCount === 1 ? "is" : "are"} new since then (marked New).` : "nothing new since then."}</p> : null}
        {!plan.rows.length ? <Notice tone="ok">Canvas matches Blackbaud for these classes.</Notice> : <>
          <div className="plan-kinds" role="group" aria-label="Show">
            <button type="button" className="chip" aria-pressed={!kind} onClick={() => setKind("")}>Everything <span className="count">{plan.rows.length}</span></button>
            {Object.keys(KINDS).filter((k) => counts[k]).map((k) => <button key={k} type="button" className="chip" aria-pressed={kind === k} onClick={() => setKind(k)}>{KINDS[k]} <span className="count">{counts[k]}</span></button>)}
          </div>
          <div className="filters plan-filters">
            <SearchBox label="Find a change" placeholder="Find a name or course" value={q} onChange={setQ} />
            <Select aria-label="Show changes that are" auto value={state} onChange={setState} options={[["", "Any state"], ["todo", "Not made yet"], ["ticked", "Ticked"], ["unticked", "Not ticked"], ["failed", "Didn't work"], ["done", "Done"]]} />
            {plan.since ? <label className="check"><input type="checkbox" checked={newOnly} disabled={!newCount && !newOnly} onChange={(e) => setNewOnly(e.target.checked)} /> Only new since the last compare ({newCount})</label> : null}
          </div>
          <div className="plan-head">
            <Button variant="quiet" size="small" onClick={() => tick(rows.filter((r: any) => !done(r)).map((r: any) => r.id), true)}>Tick all shown</Button>
            <Button variant="quiet" size="small" onClick={() => tick(rows.filter((r: any) => !done(r)).map((r: any) => r.id), false)}>Untick all shown</Button>
            <Button variant="quiet" size="small" title="Including changes the filters hide" onClick={() => setTicked(new Set())}>Untick everything</Button>
            <Button variant="quiet" size="small" title="Everything ticked except made-inactive, links under 80% and renames" onClick={() => setTicked(new Set(plan.rows.filter((r: any) => r.default && !done(r)).map((r: any) => r.id)))}>Back to the usual ticks</Button>
            <span className="fold-all">
              <Button variant="quiet" size="small" onClick={() => setFolded(new Set(rows.map(groupOf)))}>Hide every class</Button>
              <Button variant="quiet" size="small" onClick={() => setFolded(new Set())}>Show every class</Button>
            </span>
            <span className="hint">Made-inactive, links under 80% and renames start unticked.</span>
          </div>
          {rows.length !== plan.rows.length ? <p className="u-muted u-small" role="status">{rows.length} of {plural(plan.rows.length, "change")} shown.</p> : null}
          {rows.length ? Object.entries(groups).map(([g, rs]) => {
            const open = rs.filter((r: any) => !done(r));
            const n = open.filter((r: any) => ticked.has(r.id)).length;
            return (
              <div key={g} className="plan-group">
                <div className="group-head">
                  <input type="checkbox" aria-label={`Tick every change shown for ${g}`} disabled={!open.length} checked={open.length > 0 && n === open.length}
                    ref={(el) => { if (el) el.indeterminate = n > 0 && n < open.length; }} onChange={(e) => tick(open.map((r: any) => r.id), e.target.checked)} />
                  <h3>{g}</h3>
                  <span className="u-muted u-small">{plural(rs.length, "change")}{open.length ? `, ${n} ticked` : ", all done"}</span>
                  <Button variant="quiet" size="small" className="fold" aria-expanded={!folded.has(g)} onClick={() => fold(g, !folded.has(g))}>{folded.has(g) ? "Show" : "Hide"}</Button>
                </div>
                {folded.has(g) ? null : <ul className="plan-rows">{rs.map((r: any) => {
                  const a = applied[r.id];
                  return <li key={r.id}><label>
                    <input type="checkbox" checked={ticked.has(r.id)} disabled={!!a?.ok} onChange={(e) => tick([r.id], e.target.checked)} />
                    <span className={`kind k-${r.kind}`}>{KINDS[r.kind]}</span>{r.new ? <span className="kind k-new">New</span> : null}
                    <span>{r.label}{a ? <span className={`result ${a.ok ? "ok" : "fail"}`}>{a.ok ? `  ✓ done${a.existed ? " (it was already there)" : ""}` : `  ✕ ${a.message}`}</span> : null}</span>
                  </label></li>;
                })}</ul>}
              </div>
            );
          }) : <p className="empty">No changes match these filters. <Button variant="quiet" onClick={() => { setKind(""); setQ(""); setState(""); setNewOnly(false); }}>Show everything</Button></p>}
          {hidden ? <p className="ticked-note">{plural(hidden, "ticked change")} {hidden === 1 ? "isn't" : "aren't"} shown by these filters but will be made too.</p> : null}
        </>}
      </Sheet>
      <Problems all={plan.problems || []} />
      <Classes plan={plan} />
    </>
  );
}

// After applying: one message to each teacher with new courses, previewed first.
function Tell({ plan }: { plan: any }) {
  const applied = plan.applied || {};
  const [out, setOut] = useState<any>(null);
  const [busy, setBusy] = useState("");
  const [sent, setSent] = useState("");
  if (!plan.id || !plan.rows.some((r: any) => (r.kind === "course" || r.kind === "teacher") && applied[r.id]?.ok)) return null;
  return (
    <Sheet title="Tell teachers their courses are ready">
      <p className="u-muted">One message to each teacher with a new course from this compare: a link to each course, and whether it's linked to a blueprint, copied from last year, or empty. By email where Insights sends email, otherwise a Canvas message. You see them before anything is sent, and each teacher is told once.</p>
      {sent ? <Notice tone="ok">{sent}</Notice> : <>
        <div className="copy-row"><Button busy={busy === "preview" && "Working them out…"} onClick={async () => {
          setBusy("preview");
          try { const o = await api<any>(`/api/rosters/runs/${plan.id}/teachers`, {}); if (!o.messages.length) setSent(o.already ? "Every teacher with new courses here has been told." : "No teacher has a new course from this compare."); else setOut(o); }
          catch (e) { err(e); } finally { setBusy(""); }
        }}>Preview the messages</Button></div>
        {out ? <>
          {out.messages.map((m: any, i: number) => <details key={i} className="preview"><summary>{m.teacher}, {plural(m.courses, "course")}</summary><p className="small">{m.subject}</p><pre className="message-body">{m.body}</pre></details>)}
          <div className="copy-row"><Button variant="primary" busy={busy === "send" && "Sending…"} onClick={async () => {
            setBusy("send");
            try { const r = await api<any>(`/api/rosters/runs/${plan.id}/teachers`, { confirm: true }); setSent(`Sent ${r.sent} of ${r.of}.`); }
            catch (e) { err(e); } finally { setBusy(""); }
          }}>Send {plural(out.messages.length, "message")}</Button></div>
        </> : null}
      </>}
    </Sheet>
  );
}

// What couldn't be matched, by kind, to search and to copy for whoever fixes it.
function Problems({ all }: { all: string[] }) {
  const [q, setQ] = useState("");
  if (!all.length) return null;
  const kindOf = (p: string) => PROBLEM_KINDS.find(([, , re]) => re.test(p))![0];
  const shown = all.filter((p) => !q || p.toLowerCase().includes(q.toLowerCase()));
  const text = PROBLEM_KINDS.map(([k, label]) => { const ps = all.filter((p) => kindOf(p) === k); return ps.length ? `${label}\n${ps.map((p) => `- ${p}`).join("\n")}` : ""; }).filter(Boolean).join("\n\n");
  return (
    <Sheet title={`Can't be matched (${all.length})`} hint="Fix these in Blackbaud or Canvas (a missing email or SIS ID, usually), then compare again. Copy the list to send to whoever fixes them.">
      <div className="filters">
        <SearchBox label="Find a problem" placeholder="Find a name or course" value={q} onChange={setQ} />
        <Button variant="quiet" onClick={() => copy(text)}>Copy the list</Button>
        {q ? <span className="u-muted u-small" role="status">{shown.length} of {all.length} shown</span> : null}
      </div>
      {PROBLEM_KINDS.map(([k, label]) => {
        const ps = shown.filter((p) => kindOf(p) === k);
        if (!ps.length) return null;
        return <details key={`${k}:${!!q}`} className="problem-group" open={k === "match" || k === "setup" || all.length <= 12 || !!q || undefined}>
          <summary>{label} ({ps.length})</summary><ul className="problems">{ps.map((p, i) => <li key={i}>{p}</li>)}</ul></details>;
      })}
    </Sheet>
  );
}

function Classes({ plan }: { plan: any }) {
  const [show, setShow] = useState("");
  const [saved, setSaved] = useState<Record<string, string>>({});
  const classes: any[] = plan.classes || [];
  const stateOf = (c: any) => (c.canvas ? "linked" : c.link ? "suggested" : "new");
  const n = { linked: 0, suggested: 0, new: 0 } as Record<string, number>;
  classes.forEach((c) => { n[stateOf(c)]++; });
  const rows = classes.filter((c) => !show || stateOf(c) === show);
  return (
    <Sheet title={`Classes (${classes.length})`} hint="Each Blackbaud class and its Canvas section. To pair a class with an existing section by hand, or have it get a new one, choose here and compare again.">
      <DataTable id="bb-classes" rows={rows} rowKey={(c: any) => String(c.lead)} noun={["class", "classes"]} findLabel="Find a class or teacher"
        group={{ of: (c: any) => ({ new: "Not in Canvas yet", suggested: "With a suggested section", linked: "Linked to a Canvas section" } as Record<string, string>)[stateOf(c)], order: ["Not in Canvas yet", "With a suggested section", "Linked to a Canvas section"] }}
        findText={(c: any) => `${c.course} ${c.label} ${(c.teachers || []).join(" ")}`}
        tools={<Select aria-label="Show classes that are" auto value={show} onChange={setShow} options={[["", "Every class"], ["linked", `Linked to a Canvas section (${n.linked})`], ["suggested", `With a suggested section (${n.suggested})`], ["new", `Not in Canvas yet (${n.new})`]]} />}
        columns={[
          { key: "course", label: "Course", rowHeader: true, sort: (c: any) => c.course, render: (c: any) => c.course },
          { key: "label", label: "Section", sort: (c: any) => c.label, render: (c: any) => c.label },
          { key: "span", label: "Runs", sort: (c: any) => c.span, render: (c: any) => c.span },
          { key: "students", label: "Students", num: true, sort: (c: any) => c.students, render: (c: any) => c.students },
          { key: "teachers", label: "Teachers", sort: (c: any) => (c.teachers || []).join(", "), render: (c: any) => (c.teachers || []).join(", ") },
          { key: "canvas", label: "In Canvas", render: (c: any) => <>
            <select aria-label={`Canvas section for ${c.course} ${c.label}`} defaultValue="" onChange={async (e) => {
              const v = e.target.value;
              try { await api("/api/rosters/link", { year: plan.year, lead: c.lead, section_id: v === "" ? null : Number(v) }); setSaved({ ...saved, [c.lead]: "Saved. Compare again to see what it means." }); }
              catch (er) { err(er); }
            }}>
              <option value="">{c.canvas ? `Linked: ${c.canvas.course}, ${c.canvas.name}` : c.link ? `Suggested: ${c.link.name} (${c.link.share}%)` : "Not in Canvas yet"}</option>
              <option value="0">Make it a new section</option>
              {(plan.unlinked || []).map((s: any) => <option key={s.id} value={String(s.id)}>Link to {s.course}, {s.name}</option>)}
            </select>
            {saved[c.lead] ? <span className="u-muted u-small"> {saved[c.lead]}</span> : null}
          </> },
        ]} />
      {(plan.skipped || []).length ? <p className="hint">Left out by your pattern: {plan.skipped.join(", ")}</p> : null}
    </Sheet>
  );
}

// --- Attendance --------------------------------------------------------------------------------

function Attendance() {
  const qc = useQueryClient();
  const q = useQuery<any>({ queryKey: ["/api/attendance"] });
  const [excuse, setExcuse] = useState<string | null>(null);
  if (q.isPending) return <Loading label="Loading planned absences…" />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const d = q.data;
  const ex = excuse ?? (d.excuse_type_id ? String(d.excuse_type_id) : "");
  const reload = () => qc.invalidateQueries({ queryKey: ["/api/attendance"] });
  const PLAN: Record<string, string> = { approved: "All teachers approved", changes: "Changes asked for", waiting: "Waiting on teachers" };
  return (
    <div className="u-stack">
      {d.problem ? <Notice tone="error">{d.problem}</Notice> : null}
      <Sheet title="Your Blackbaud sign-in">
        {d.me ? <div className="signin-bar"><Notice tone="ok">Signed in to Blackbaud as {d.me.name} until {when(d.me.until)}.</Notice>
          <Button variant="quiet" onClick={async () => { try { await api("/api/blackbaud/disconnect", { me: true }); await reload(); } catch (e) { err(e); } }}>Sign out of Blackbaud</Button></div>
          : <div className="signin-bar"><Button variant="primary" onClick={() => openSignin("me")}>Sign in to Blackbaud</Button><Button variant="quiet" onClick={() => reload()}>Check again</Button>
            <span className="hint">Records are sent as you, so Blackbaud checks your Attendance Manager role. The sign-in lasts an hour.</span></div>}
        <div className="copy-row">
          <label htmlFor="bbExcuse">Excuse</label>
          <select id="bbExcuse" value={ex} onChange={(e) => setExcuse(e.target.value)}><option value="">Choose the excuse…</option>
            {d.excuses.map((x: any) => <option key={x.id} value={String(x.id)}>{x.name}{x.category ? ` (${x.category})` : ""}</option>)}</select>
          <Button variant="quiet" onClick={async () => { try { await api("/api/blackbaud/attendance-choice", { changes: { excuse_type_id: Number(ex || 0) } }); toast("Saved as the usual excuse."); } catch (e) { err(e); } }}>Use this every time</Button>
        </div>
      </Sheet>
      <Sheet title="Planned absences" hint="One record per absence, covering its days. Insights sends nothing until you've seen it and chosen Send. Change or remove a record in Blackbaud.">
        {d.absences.length ? <div className="u-table-wrap"><table className="absence-table">
          <thead><tr>{["Student", "Dates", "Reasons", "Plan", "Blackbaud"].map((t) => <th key={t} scope="col">{t}</th>)}</tr></thead>
          <tbody>{d.absences.map((a: any) => <tr key={a.id}>
            <td>{a.student}</td><td>{day(a.start)}{a.end !== a.start ? ` – ${day(a.end)}` : ""}</td><td>{a.reasons.join(", ")}</td><td>{PLAN[a.approval] || ""}</td>
            <td><Record a={a} excuse={ex} signedIn={!!d.me} /></td>
          </tr>)}</tbody>
        </table></div> : <p className="empty">No planned absences in the last 45 days or coming up.</p>}
      </Sheet>
    </div>
  );
}

function Record({ a: start, excuse, signedIn }: { a: any; excuse: string; signedIn: boolean }) {
  const [a, setA] = useState(start);
  const [preview, setPreview] = useState<any>(null);
  const [busy, setBusy] = useState("");
  if (a.recorded) return <><span>Recorded {when(a.recorded.at)} by {a.recorded.by} ({a.recorded.excuse})</span>
    {a.changed_after ? <p className="status error">The absence changed after it was recorded. Change the record in Blackbaud.</p> : null}</>;
  if (a.status === "cancelled") return <>Cancelled</>;
  if (preview) return (
    <div className="preview"><p>Insights will send this one record to Blackbaud:</p>
      <dl><dt>Student</dt><dd>{preview.student} (Blackbaud {preview.blackbaud_id})</dd>
        <dt>Days</dt><dd>{day(preview.begin)}{preview.days > 1 ? ` to ${day(preview.end)} (${preview.days} days)` : ""}, all day</dd>
        <dt>Excuse</dt><dd>{preview.excuse}</dd><dt>Comment</dt><dd>{preview.comment}</dd><dt>Sent as</dt><dd>{preview.as}</dd></dl>
      <div className="copy-row">
        <Button variant="primary" busy={busy === "send" && "Sending…"} onClick={async () => {
          setBusy("send");
          try { const res = await api<any>(`/api/attendance/${a.id}`, { excuse_type_id: Number(excuse || 0), confirm: true }); setA({ ...a, ...res.absence }); setPreview(null); toast("Recorded in Blackbaud."); }
          catch (e) { err(e); } finally { setBusy(""); }
        }}>Send to Blackbaud</Button>
        <Button variant="quiet" onClick={() => setPreview(null)}>Cancel</Button>
      </div>
    </div>
  );
  return <Button disabled={!signedIn} title={signedIn ? undefined : "Sign in to Blackbaud first"} busy={busy === "check" && "Checking…"} onClick={async () => {
    setBusy("check");
    try { setPreview((await api<any>(`/api/attendance/${a.id}`, { excuse_type_id: Number(excuse || 0) })).preview); } catch (e) { err(e); } finally { setBusy(""); }
  }}>Record in Blackbaud</Button>;
}
