// Sign-in (insights/signin.py): who signed in through Sign In App today, by grade; students not signing in
// regularly, by the school's rules; each person's history; staff; and Setup for admins.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { api } from "../../lib/api";
import { appName } from "../../lib/boot";
import { remember } from "../../shell/Find";
import { Button, Check, Figure, Figures, Labelled, Loading, Notice, NumberInput, PageHead, Select, Sheet, Switch, Tag, TextArea, TextInput, plural } from "../../ui/basics";
import { FieldGroup, Full } from "../../ui/fieldgroup";
import { Dialog } from "../../ui/overlay";
import { Segmented } from "../../ui/pick";
import { DataTable } from "../../ui/table";
import { toast } from "../../ui/toast";
import "./signin.css";

const KEY = ["/api/signin"];
const err = (e: unknown) => toast((e as Error).message, { kind: "error" });
const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${v.toFixed(1)}%`);
const longDay = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
const shortDay = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric" });
const STATE: Record<string, string> = { in: "Signed in", absent: "Absent", missing: "Not signed in", unmatched: "Not matched", none: "" };

export default function SignIn() {
  const q = useQuery<any>({ queryKey: KEY });
  const [tab, setTab] = useState("today");
  const [who, setWho] = useState<{ id: string; kind: string } | null>(null);
  useEffect(() => { document.title = `Sign-in · ${appName()}`; remember("Sign-in"); }, []);
  if (q.isPending) return <><PageHead kicker="Records" title="Sign-in" /><Loading /></>;
  if (q.error) return <><PageHead kicker="Records" title="Sign-in" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  const tabs: [string, string][] = [["today", "Today"], ["regular", `Not signing in${d.flagged.length ? ` (${d.flagged.length})` : ""}`], ["least", "Least signed in"], ["staff", "Staff"]];
  if (d.admin) tabs.push(["setup", "Setup"]);
  const open = (id: string, kind = "students") => setWho({ id, kind });
  return (
    <div className="si-page">
      <PageHead kicker="Records" title="Sign-in" actions={<Segmented label="Show" value={tab} onChange={setTab} options={tabs} />} />
      {!d.config.on && tab !== "setup" ? <Notice>Sign-in isn't switched on yet.{d.admin ? " Set it up under Setup." : " An Insights admin sets it up."}</Notice> : null}
      {d.status?.error && tab !== "setup" ? <Notice tone="error">The last run stopped: {d.status.error}</Notice> : null}
      {tab === "today" ? <Today d={d} open={open} /> : tab === "regular" ? <Regular d={d} open={open} /> : tab === "least" ? <Least d={d} open={open} /> : tab === "staff" ? <Staff open={open} /> : <Setup d={d} />}
      {who ? <Person who={who} onClose={() => setWho(null)} /> : null}
    </div>
  );
}

function Trend({ points }: { points: any[] }) {
  // One line: the school's share of expected students who signed in, each school day kept.
  const pts = points.filter((p) => p.share !== null);
  if (pts.length < 2) return null;
  const W = 640, H = 140, L = 34, B = 22, T = 8;
  const x = (i: number) => L + (i * (W - L - 8)) / (pts.length - 1);
  const y = (v: number) => T + ((100 - v) * (H - T - B)) / 100;
  return (
    <figure className="si-trend">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Share signed in each school day, from ${shortDay(pts[0].day)} to ${shortDay(pts[pts.length - 1].day)}`}>
        {[0, 50, 100].map((v) => <g key={v}><line x1={L} x2={W - 8} y1={y(v)} y2={y(v)} className="si-grid" /><text x={L - 6} y={y(v) + 4} className="si-axis" textAnchor="end">{v}%</text></g>)}
        <polyline className="si-line" points={pts.map((p, i) => `${x(i)},${y(p.share)}`).join(" ")} />
        {pts.map((p, i) => <circle key={p.day} cx={x(i)} cy={y(p.share)} r={4} className="si-dot"><title>{`${shortDay(p.day)}: ${pct(p.share)} (${p.in} of ${p.expected})`}</title></circle>)}
        <text x={L} y={H - 4} className="si-axis">{shortDay(pts[0].day)}</text>
        <text x={W - 8} y={H - 4} className="si-axis" textAnchor="end">{shortDay(pts[pts.length - 1].day)}</text>
      </svg>
      <figcaption className="u-small u-muted">Share of expected students who signed in, each school day kept this year.</figcaption>
    </figure>
  );
}

function Today({ d, open }: { d: any; open: (id: string) => void }) {
  const s = d.latest;
  if (!s) return <Sheet><p className="u-muted">No school day worked out yet.{d.admin ? " Setup → Read the last school days builds up history." : ""}</p></Sheet>;
  return (
    <>
      <Sheet title={longDay(s.day)} hint="Expected means enrolled in Blackbaud and not marked absent there.">
        <Figures>
          <Figure value={`${s.total.in}/${s.total.expected}`} label={`expected students signed in · ${pct(s.share)}`} />
          <Figure value={s.total.absent} label="absent in Blackbaud" />
          <Figure value={s.total.missing} label="not signed in" hot={s.total.missing > 0} />
          {s.staff.of ? <Figure value={`${s.staff.in}/${s.staff.of}`} label="staff signed in" /> : null}
        </Figures>
        <Trend points={d.trend} />
      </Sheet>
      <div className="si-split">
        <Sheet title="By grade">
          <DataTable id="signin-grades" rows={s.grades} rowKey={(g: any) => g.grade} noun={["grade", "grades"]}
            columns={[{ key: "grade", label: "Grade", rowHeader: true, sort: (g: any) => g.grade, render: (g: any) => g.grade },
              { key: "in", label: "Signed in", num: true, sort: (g: any) => g.in, render: (g: any) => `${g.in}/${g.expected}` },
              { key: "share", label: "Share", num: true, sort: (g: any) => g.share ?? -1, render: (g: any) => pct(g.share) },
              { key: "absent", label: "Absent", num: true, sort: (g: any) => g.absent, render: (g: any) => g.absent },
              { key: "missing", label: "Not signed in", num: true, sort: (g: any) => g.missing, render: (g: any) => g.missing }]} />
        </Sheet>
        <Sheet title="Expected but not signed in">
          {s.missing.length ? s.missing.map((g: any) => <div key={g.grade} className="si-group">
            <h3 className="u-small">Grade {g.grade}</h3>
            <ul className="si-names">{g.people.map((p: any) => <li key={p.id}><button type="button" className="u-link" onClick={() => open(p.id)}>{p.name}</button>
              {p.unmatched ? <> <Tag tone="amber">not matched</Tag></> : null}</li>)}</ul>
          </div>) : <p className="u-muted">Everyone expected signed in.</p>}
        </Sheet>
      </div>
      {d.notes.length ? <Sheet title="To look at"><ul className="si-notes">{d.notes.map((n: string, i: number) => <li key={i}>{n}</li>)}</ul></Sheet> : null}
    </>
  );
}

/** Ticked rows, and the button that writes to those students and/or their advisors. */
function usePick() {
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const pick = { has: (r: any) => ticked.has(r.id), label: (r: any) => `Tick ${r.name}`,
    set: (rows: any[], on: boolean) => setTicked((t) => { const n = new Set(t); rows.forEach((r) => (on ? n.add(r.id) : n.delete(r.id))); return n; }) };
  return { ticked, pick, clear: () => setTicked(new Set()) };
}

function Regular({ d, open }: { d: any; open: (id: string) => void }) {
  const c = d.config;
  const rules = [c.use_streak ? `missed ${c.streak} school days in a row` : "", c.use_share ? `signed in on under ${c.share}% of the last ${c.window} school days` : ""].filter(Boolean);
  const { ticked, pick, clear } = usePick();
  return (
    <Sheet title="Not regularly signing in" hint={rules.length ? `By the school's rules: ${rules.join(", or ")}. Days absent in Blackbaud don't count either way.` : "No rules are switched on (Setup)."}>
      <DataTable id="signin-flagged" rows={d.flagged} rowKey={(f: any) => f.id} noun={["student", "students"]} findText={(f: any) => f.name}
        onOpen={(f: any) => open(f.id)} empty={<p className="u-muted">Nobody, by the school's rules.</p>} pick={pick}
        tools={<Write d={d} ids={[...ticked]} done={clear} />}
        columns={[{ key: "name", label: "Student", rowHeader: true, sort: (f: any) => f.name, render: (f: any) => <>{f.name}{f.unmatched ? <> <Tag tone="amber">not matched</Tag></> : null}</> },
          { key: "grade", label: "Grade", sort: (f: any) => f.grade, render: (f: any) => f.grade },
          { key: "streak", label: "Missed in a row", num: true, sort: (f: any) => f.streak, render: (f: any) => f.streak },
          { key: "share", label: "Lately", num: true, sort: (f: any) => f.share, render: (f: any) => `${f.share}% of ${f.days}` },
          { key: "advisors", label: "Advisor", sort: (f: any) => f.advisors, render: (f: any) => f.advisors || <span className="u-muted">None set</span> },
          { key: "told", label: "Since", sort: (f: any) => f.told, render: (f: any) => (f.told ? shortDay(f.told) : "") }]} />
    </Sheet>
  );
}

function Least({ d, open }: { d: any; open: (id: string) => void }) {
  const q = useQuery<any>({ queryKey: ["/api/signin/everyone"] });
  const { ticked, pick, clear } = usePick();
  if (q.isPending) return <Loading />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const rows = q.data?.students || [];
  return (
    <Sheet title="Least signed in" hint="Every student this school year, fewest school days signed in first. Days absent in Blackbaud aren't counted.">
      <DataTable id="signin-least" rows={rows} rowKey={(r: any) => r.id} noun={["student", "students"]} findText={(r: any) => `${r.name} ${r.advisors}`}
        onOpen={(r: any) => open(r.id)} pick={pick} tools={<Write d={d} ids={[...ticked]} done={clear} />}
        empty={<p className="u-muted">No school days read yet.</p>}
        columns={[{ key: "name", label: "Student", rowHeader: true, sort: (r: any) => r.name, render: (r: any) => <>{r.name}{r.unmatched ? <> <Tag tone="amber">not matched</Tag></> : null}</> },
          { key: "grade", label: "Grade", sort: (r: any) => r.grade, render: (r: any) => r.grade },
          { key: "share", label: "Signed in", num: true, sort: (r: any) => r.share ?? -1, render: (r: any) => <span className="si-share"><span className="si-bar" aria-hidden="true"><span style={{ width: `${r.share ?? 0}%` }} /></span>{r.in} of {r.of} ({pct(r.share)})</span> },
          { key: "streak", label: "Missed in a row", num: true, sort: (r: any) => r.streak, render: (r: any) => r.streak || "" },
          { key: "last", label: "Last signed in", sort: (r: any) => r.last, render: (r: any) => (r.last ? shortDay(r.last) : "Never") },
          { key: "advisors", label: "Advisor", sort: (r: any) => r.advisors, render: (r: any) => r.advisors || <span className="u-muted">None set</span> }]} />
    </Sheet>
  );
}

const FIELDS_HINT = "You can use {first}, {name}, {grade} and {why}.";

function Write({ d, ids, done }: { d: any; ids: string[]; done: () => void }) {
  const [open, setOpen] = useState(false);
  const [to, setTo] = useState<string[]>(["advisor"]);
  const [m, setM] = useState<any>(() => ({ student_subject: d.config.student_subject, student_message: d.config.student_message,
    advisor_subject: d.config.advisor_subject, advisor_message: d.config.advisor_message }));
  const [busy, setBusy] = useState(false);
  const up = (k: string) => (v: string) => setM((x: any) => ({ ...x, [k]: v }));
  const flip = (k: string) => (v: boolean) => setTo((t) => (v ? [...t, k] : t.filter((x) => x !== k)));
  const send = async () => {
    setBusy(true);
    try {
      const r = await api<any>("/api/signin/message", { ids, to, ...m });
      const said = [to.includes("student") ? plural(r.sent.student, "student") : "", to.includes("advisor") ? plural(r.sent.advisor, "advisor") : ""].filter(Boolean).join(" and ");
      toast(`Sent to ${said} in Canvas.${r.not_found.length ? ` No Canvas account found for ${r.not_found.join(", ")}.` : ""}`);
      setOpen(false); done();
    } catch (e) { err(e); } finally { setBusy(false); }
  };
  return (
    <>
      <Button disabled={!ids.length} onClick={() => setOpen(true)}>{ids.length ? `Message about ${plural(ids.length, "student")}` : "Tick students to message"}</Button>
      {open ? (
        <Dialog open onOpenChange={setOpen} wide title={`Message about ${plural(ids.length, "student")}`}
          description="Each person gets their own Canvas message, from you, with the student's details filled in.">
          <div className="si-checks">
            <Check checked={to.includes("advisor")} onChange={flip("advisor")}>Their advisors</Check>
            <Check checked={to.includes("student")} onChange={flip("student")} disabled={!d.students_on}>The students</Check>
          </div>
          {!d.students_on ? <p className="u-small u-muted">Messages to students are off for Insights (Settings → Messages and emails).</p> : null}
          {to.includes("advisor") ? <FieldGroup title="To advisors">
            <Full><Labelled label="Subject">{(id) => <TextInput id={id} value={m.advisor_subject} onChange={up("advisor_subject")} />}</Labelled></Full>
            <Full><Labelled label="Message" hint={FIELDS_HINT}>{(id) => <TextArea id={id} rows={4} value={m.advisor_message} onChange={up("advisor_message")} />}</Labelled></Full>
          </FieldGroup> : null}
          {to.includes("student") ? <FieldGroup title="To students">
            <Full><Labelled label="Subject">{(id) => <TextInput id={id} value={m.student_subject} onChange={up("student_subject")} />}</Labelled></Full>
            <Full><Labelled label="Message" hint={FIELDS_HINT}>{(id) => <TextArea id={id} rows={4} value={m.student_message} onChange={up("student_message")} />}</Labelled></Full>
          </FieldGroup> : null}
          <div className="si-actions">
            <Button variant="primary" busy={busy} disabled={!to.length} onClick={send}>Send in Canvas</Button>
            <Button onClick={() => setOpen(false)}>Cancel</Button>
          </div>
        </Dialog>
      ) : null}
    </>
  );
}

function Staff({ open }: { open: (id: string, kind?: string) => void }) {
  const q = useQuery<any>({ queryKey: ["/api/signin/staff"] });
  if (q.isPending) return <Loading />;
  const rows = q.data?.staff || [];
  return (
    <Sheet title="Staff" hint="The Sign In App staff group's members, and the school days they signed in.">
      <DataTable id="signin-staff" rows={rows} rowKey={(r: any) => r.id} noun={["person", "people"]} findText={(r: any) => r.name}
        onOpen={(r: any) => open(r.id, "staff")} empty={<p className="u-muted">No staff group chosen, or no days kept yet.</p>}
        columns={[{ key: "name", label: "Name", rowHeader: true, sort: (r: any) => r.name, render: (r: any) => r.name },
          { key: "today", label: "Latest day", sort: (r: any) => r.today, render: (r: any) => STATE[r.today] || "" },
          { key: "in", label: "Days signed in", num: true, sort: (r: any) => r.in, render: (r: any) => `${r.in} of ${r.days}` },
          { key: "share", label: "Share", num: true, sort: (r: any) => r.share ?? -1, render: (r: any) => pct(r.share) }]} />
    </Sheet>
  );
}

function Person({ who, onClose }: { who: { id: string; kind: string }; onClose: () => void }) {
  const q = useQuery<any>({ queryKey: [`/api/signin/person?id=${encodeURIComponent(who.id)}&kind=${who.kind}`] });
  const p = q.data;
  const counted = (p?.days || []).filter((x: any) => x.s !== "none");
  return (
    <Dialog open onOpenChange={(v) => { if (!v) onClose(); }} wide title={p ? p.name : "Sign-in history"}
      description={p ? `${p.grade ? `Grade ${p.grade} · ` : ""}${counted.filter((x: any) => x.s === "in").length} of ${counted.filter((x: any) => x.s !== "absent").length} school days signed in${p.matched ? ` · Sign In App: ${p.matched}` : ""}` : undefined}>
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> :
        <ol className="si-days" aria-label="School days, oldest first">{counted.map((x: any) =>
          <li key={x.day} className={`si-day is-${x.s}`}><span className="si-day-date">{shortDay(x.day)}</span><span className="si-day-what">{STATE[x.s]}{x.at ? ` ${x.at}` : ""}</span></li>)}</ol>}
    </Dialog>
  );
}

function Setup({ d }: { d: any }) {
  const qc = useQueryClient();
  const [f, setF] = useState<any>(() => ({ ...d.config, key: "", secret: "" }));
  const [busy, setBusy] = useState("");
  const lists = useQuery<any>({ queryKey: ["/api/signin/lists"], enabled: d.connected, retry: false });
  const up = (k: string) => (v: any) => setF((x: any) => ({ ...x, [k]: v }));
  const save = async (body: any = f, done = "Saved.") => {
    setBusy("save");
    try {
      const { matches: _m, ...rest } = body;
      const v = await api<any>("/api/signin", rest);
      qc.setQueryData(KEY, v);
      setF((x: any) => ({ ...x, key: "", secret: "" }));
      qc.invalidateQueries({ queryKey: ["/api/signin/lists"] });
      toast(done);
    } catch (e) { err(e); } finally { setBusy(""); }
  };
  const read = async (days: number) => {
    setBusy(`read${days}`);
    try { const v = await api<any>("/api/signin/read", { days }); qc.setQueryData(KEY, v); toast(`Read ${plural(v.read.length, "school day")}.`); }
    catch (e) { err(e); } finally { setBusy(""); }
  };
  const sites = lists.data?.sites || [], groups = lists.data?.groups || [], excuses = lists.data?.excuses || [];
  const opts = (rows: any[], blank: string) => [["", blank], ...rows.map((r: any) => [r.id, r.name])] as [string, string][];
  const [matchFor, setMatchFor] = useState("");
  const [matchTo, setMatchTo] = useState("");
  const members = useMemo(() => d.members || [], [d.members]);
  return (
    <div className="si-split">
      <Sheet title="Setup" tone="setup">
        <FieldGroup title="Sign In App">
          <Full><Switch checked={!!f.on} onChange={up("on")} label="Work out sign-in each school day" /></Full>
          <Labelled label="Sign In App's address" hint="The API client's base URL.">{(id) => <TextInput id={id} value={f.base_url} onChange={up("base_url")} placeholder="https://backend.signinapp.com" />}</Labelled>
          <Labelled label="API key" hint={d.connected ? "Saved. Paste a new one to replace it." : "Sign In App: Manage → Integrations → API clients."}>{(id) => <TextInput id={id} value={f.key} onChange={up("key")} autoComplete="off" />}</Labelled>
          <Labelled label="API secret">{(id) => <TextInput id={id} type="password" value={f.secret} onChange={up("secret")} autoComplete="new-password" />}</Labelled>
          {lists.error ? <Full><Notice tone="error">{(lists.error as Error).message}</Notice></Full> : null}
          <Labelled label="Site">{(id) => <Select id={id} value={f.site_id} onChange={up("site_id")} options={opts(sites, sites.length ? "Choose the site" : "Save the key first")} />}</Labelled>
          <Labelled label="Students' group">{(id) => <Select id={id} value={f.student_group} onChange={up("student_group")} options={opts(groups, "Choose a group")} />}</Labelled>
          <Labelled label="Staff group (optional)">{(id) => <Select id={id} value={f.staff_group} onChange={up("staff_group")} options={opts(groups, "No staff")} />}</Labelled>
        </FieldGroup>
        <FieldGroup title="Absent in Blackbaud">
          <Full><p className="u-small u-muted">Students absent in Blackbaud aren't expected to sign in. Choose the excuse types that mean absent, or leave them all unticked and use words.</p>
            <div className="si-checks">{excuses.map((x: any) => <Check key={x.id} checked={(f.absent_ids || []).includes(x.id)}
              onChange={(v) => up("absent_ids")(v ? [...(f.absent_ids || []), x.id] : (f.absent_ids || []).filter((y: number) => y !== x.id))}>{x.name}</Check>)}</div></Full>
          <Labelled label="Words that mean absent" hint="Used when no excuse types are ticked.">{(id) =>
            <TextInput id={id} value={(f.absent_words || []).join(", ")} onChange={(v) => up("absent_words")(v.split(","))} />}</Labelled>
          <Labelled label="Words that never mean absent" hint="Checked first, so a tardy is never an absence.">{(id) =>
            <TextInput id={id} value={(f.not_absent_words || []).join(", ")} onChange={(v) => up("not_absent_words")(v.split(","))} />}</Labelled>
        </FieldGroup>
        <FieldGroup title="Not regularly signing in">
          <Full className="si-rule"><Check checked={!!f.use_streak} onChange={up("use_streak")}>Missed</Check>
            <NumberInput aria-label="School days in a row" min={1} max={30} value={f.streak} onChange={up("streak")} /><span>school days in a row</span></Full>
          <Full className="si-rule"><Check checked={!!f.use_share} onChange={up("use_share")}>Signed in on under</Check>
            <NumberInput aria-label="Share" min={1} max={100} value={f.share} onChange={up("share")} /><span>% of the last</span>
            <NumberInput aria-label="School days" min={3} max={60} value={f.window} onChange={up("window")} /><span>school days</span></Full>
        </FieldGroup>
        <FieldGroup title="Who hears">
          <Labelled label="Slack channel for the daily summary" hint="Invite Insights' Slack app to the channel. Blank for none.">{(id) =>
            <TextInput id={id} value={f.slack_channel} onChange={up("slack_channel")} placeholder="attendance" />}</Labelled>
          <Full><p className="u-small u-muted">The people named for Sign-in (Settings → People) hear when a student starts not signing in regularly, in their notifications and in Slack if they use it.</p></Full>
          <Full><Switch checked={!!f.tell_advisors} onChange={up("tell_advisors")} label="Tell the student's advisors too, when it starts" /></Full>
          <Labelled label="Advisors' subject">{(id) => <TextInput id={id} value={f.advisor_subject} onChange={up("advisor_subject")} />}</Labelled>
          <Full><Labelled label="Advisors' message" hint={`${FIELDS_HINT} Advisors come from Settings → Advisees.`}>{(id) => <TextArea id={id} rows={3} value={f.advisor_message} onChange={up("advisor_message")} />}</Labelled></Full>
          <Labelled label="Students' subject">{(id) => <TextInput id={id} value={f.student_subject} onChange={up("student_subject")} />}</Labelled>
          <Full><Labelled label="Students' message" hint={`${FIELDS_HINT} Students are written to only when someone ticks them and presses Message, in Canvas, from that person.`}>{(id) =>
            <TextArea id={id} rows={3} value={f.student_message} onChange={up("student_message")} />}</Labelled></Full>
          <Full><p className="u-small u-muted">{d.linked} of {d.students} students are linked to their Canvas account (each read links them).</p></Full>
        </FieldGroup>
        <div className="si-actions"><Button variant="primary" busy={busy === "save"} onClick={() => save()}>Save</Button></div>
      </Sheet>
      <div>
        <Sheet title="Read now" hint="The job works the day out at the time IT set (python3 scripts/setup.py signin) and again in the evening.">
          <div className="si-actions">
            <Button busy={busy === "read1"} disabled={!d.config.site_id} onClick={() => read(1)}>Work out today now</Button>
            <Button busy={busy === "read10"} disabled={!d.config.site_id} onClick={() => read(10)}>Read the last 10 school days</Button>
          </div>
          {d.status?.at ? <p className="u-small u-muted">Last run {new Date(d.status.at).toLocaleString()}: {d.status.ok ? "worked" : `stopped (${d.status.error})`}.</p> : null}
        </Sheet>
        <Sheet title="Students not matched" hint="Matched by email, or else by a name only one Sign In App entry has. Match the rest by hand.">
          {d.unmatched.length ? <>
            <Labelled label="Student">{(id) => <Select id={id} value={matchFor} onChange={setMatchFor} options={[["", "Choose a student"], ...d.unmatched.map((u: any) => [u.id, `${u.name} (grade ${u.grade})`])] as [string, string][]} />}</Labelled>
            <Labelled label="Their Sign In App entry">{(id) => <Select id={id} value={matchTo} onChange={setMatchTo} options={[["", "Choose an entry"], ...members.map((m: any) => [m.id, m.name])] as [string, string][]} />}</Labelled>
            <div className="si-actions"><Button disabled={!matchFor || !matchTo} busy={busy === "save"} onClick={() => save({ match: { bb: matchFor, sia: matchTo } }, "Matched. It counts from the next read.")}>Match</Button></div>
          </> : <p className="u-muted">Every student is matched.</p>}
          {Object.keys(d.config.matches || {}).length ? <p className="u-small u-muted">{plural(Object.keys(d.config.matches).length, "student")} matched by hand.</p> : null}
        </Sheet>
      </div>
    </div>
  );
}
