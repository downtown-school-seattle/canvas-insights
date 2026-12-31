// Class calendars (insights/class_calendars.py): everyone's classes from Blackbaud in their own Google Calendar,
// colour-coded and kept up to date by the insights-calendars job. Where it stands, setup, colours, and trying it
// on one person before switching it on.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { appName } from "../../lib/boot";
import { remember } from "../../shell/Find";
import { AppLink } from "../../shell/Shell";
import { Button, Check, Figure, Figures, Labelled, Loading, Notice, PageHead, Select, Sheet, Switch, Tag, TextArea, TextInput, plural } from "../../ui/basics";
import { FieldGroup, Full } from "../../ui/fieldgroup";
import { useConfirm } from "../../ui/overlay";
import { Segmented } from "../../ui/pick";
import { toast } from "../../ui/toast";
import "./calendars.css";

const KEY = ["/api/class-calendars"];
const err = (e: unknown) => toast((e as Error).message, { kind: "error" });
const MODES: Record<string, string> = { changes: "changes", full: "full check", remove: "taking out", person: "one person" };

function when(iso: string) {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function Swatch({ hex, name }: { hex: string; name?: string }) {
  return <span className="cc-swatch" style={{ background: hex }} title={name} aria-hidden={name ? undefined : true} />;
}

function Colours({ colors, value, onChange, label }: { colors: any[]; value: string; onChange: (v: string) => void; label: string }) {
  return (
    <fieldset className="cc-colours">
      <legend className="u-small">{label}</legend>
      {colors.map((c) => <label key={c.id} className={c.id === value ? "is-on" : ""}>
        <input type="radio" name={label} value={c.id} checked={c.id === value} onChange={() => onChange(c.id)} />
        <Swatch hex={c.hex} /><span className="cc-colour-name">{c.name}</span>
      </label>)}
    </fieldset>
  );
}

export default function ClassCalendars() {
  // While a run is going (or asked for), look again every few seconds; the run itself is on the server.
  const q = useQuery<any>({ queryKey: KEY, refetchInterval: (query) => {
    const v: any = query.state.data;
    return v?.live?.running || v?.asked?.mode ? 4000 : false;
  } });
  useEffect(() => { document.title = `Class calendars · ${appName()}`; remember("Class calendars"); }, []);
  if (q.isPending) return <><PageHead kicker="Admin" title="Class calendars" /><Loading /></>;
  if (q.error) return <><PageHead kicker="Admin" title="Class calendars" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  return (
    <div className="cc-page">
      <PageHead kicker="Admin" title="Class calendars" />
      {!d.connected ? <Notice tone="warn">Class calendars read class times from Blackbaud. <AppLink href="/blackbaud">Connect Blackbaud</AppLink> first.</Notice> : null}
      <Standing d={d} />
      <div className="cc-split">
        <Setup d={d} />
        <TryOne d={d} />
      </div>
    </div>
  );
}

function Standing({ d }: { d: any }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [busy, setBusy] = useState("");
  const s = d.status || {};
  const ask = async (mode: string) => {
    if (mode === "remove" && !(await confirm({ title: "Take the classes out of everyone's calendar?", danger: true, yes: "Take them out", no: "Keep them",
      body: "Insights' class events from this month on go from every calendar it put them in, and class calendars switch off. Earlier months stay. Nothing else in anyone's calendar is touched." }))) return;
    setBusy(mode);
    try {
      if (mode === "remove") await api("/api/class-calendars", { on: false });
      const v = await api<any>("/api/class-calendars/run", { mode });
      qc.setQueryData(KEY, v);
      toast(v.started ? "Started. It runs on the server: close this page if you like, and you'll get a notification when it's done." : "Asked for: the next scheduled run does it.");
    } catch (e) { err(e); } finally { setBusy(""); }
  };
  return (
    <Sheet title="Where it stands" hint="The job checks every calendar on its schedule (each night, or each Monday, as IT set it): it puts in what changed in Blackbaud and puts back classes someone deleted or edited. Runs happen on the server, so nobody needs to keep this page open; whoever starts one hears when it's done.">
      <Live live={d.live} />
      <Figures>
        <Figure value={d.people} label="people" />
        <Figure value={d.events} label="class events" />
        <Figure value={d.with_errors} label="with a problem" hot={d.with_errors > 0} />
      </Figures>
      {s.at ? <p className="cc-last">
        Last run {when(s.at)}: {MODES[s.mode] || s.mode}{s.email ? ` (${s.email})` : ""}
        {s.error ? "" : <>, {plural(s.worked || 0, "person", "people")} updated ({s.made || 0} made, {s.changed || 0} changed, {s.removed || 0} taken out{s.replaced ? `, ${s.replaced} from the old sync replaced` : ""})</>}
        {" "}in {s.seconds ?? "?"} seconds{s.tasks > 1 ? `, split ${s.tasks} ways` : ""}.
        {" "}{s.ok === false ? <Tag tone="red">{s.error ? "Stopped" : plural(s.error_count || 0, "problem")}</Tag> : <Tag tone="green">OK</Tag>}
      </p> : <p className="u-muted">No run yet.</p>}
      {s.at && !s.error ? <p className="u-small u-muted">Blackbaud: {plural(s.days_read || 0, "day")} read{s.recovered ? `, ${plural(s.recovered, "meeting")} it left out added back from the Master Schedule` : ""}{s.issue_count ? `, ${plural(s.issue_count, "thing")} that didn't add up` : ""}.</p> : null}
      {s.error ? <Notice tone="error">{s.error}</Notice> : null}
      {(s.issues || []).length ? <details className="cc-issues"><summary>What didn't add up ({s.issue_count})</summary>
        <ul>{s.issues.map((x: any, i: number) => <li key={i}>{x.detail || x.kind}</li>)}</ul></details> : null}
      {(s.errors || []).length ? <ul className="cc-errors">{s.errors.slice(0, 8).map((e: any) => <li key={e.email}><strong>{e.email}</strong>: {e.error}</li>)}</ul> : null}
      {d.asked?.mode && !d.live?.running ? <p className="u-small u-muted">Waiting to start: {MODES[d.asked.mode] || d.asked.mode}, asked {when(d.asked.at)}. Cloud Run takes a minute or so to start it.</p> : null}
      <div className="cc-actions">
        <Button busy={busy === "changes"} disabled={!d.config.on} onClick={() => ask("changes")}>Check for changes now</Button>
        <Button busy={busy === "full"} disabled={!d.config.on} onClick={() => ask("full")}>Check every calendar now</Button>
        <Button busy={busy === "remove"} onClick={() => ask("remove")}>Take the classes out…</Button>
      </div>
    </Sheet>
  );
}

/** The run going now: what it's doing, how many calendars of how many, and that it doesn't need this page. */
function Live({ live }: { live: any }) {
  if (!live) return null;
  if (live.stuck) return <Notice tone="warn">A run started {when(live.started)} hasn't finished. It may have stopped without saying: check the job's logs, or start another.</Notice>;
  if (!live.running) return null;
  const pctDone = live.total ? Math.round((100 * live.done) / live.total) : 0;
  const what = live.phase === "reading" ? "Reading Blackbaud" : `Updating calendars: ${live.done} of ${plural(live.total, "person", "people")}`;
  return (
    <div className="cc-live" role="status" aria-live="polite">
      <p className="cc-live-what"><strong>{MODES[live.mode] ? `Running (${MODES[live.mode]})` : "Running"}</strong> · {what}</p>
      <div className="cc-live-bar" role="progressbar" aria-label="Calendars updated" aria-valuemin={0} aria-valuemax={100} aria-valuenow={live.phase === "reading" ? 0 : pctDone}>
        <span className={live.phase === "reading" ? "is-waiting" : ""} style={live.phase === "reading" ? undefined : { width: `${pctDone}%` }} />
      </div>
      <p className="u-small u-muted">
        Started {when(live.started)}{live.by ? ` by ${live.by}` : ""}{live.tasks > 1 ? `, split ${live.tasks} ways` : ""}. So far {Number(live.made).toLocaleString()} events made, {Number(live.changed).toLocaleString()} changed, {Number(live.removed).toLocaleString()} taken out{live.errors ? `, ${plural(live.errors, "problem")}` : ""}.
        {" "}It runs on the server: you can close this page.{live.by ? ` ${live.by.split(" ")[0]} gets a notification when it's done.` : ""}
      </p>
    </div>
  );
}

function Setup({ d }: { d: any }) {
  const qc = useQueryClient();
  const [f, setF] = useState<any>(() => ({ ...d.config, skip: (d.config.skip || []).join("\n") }));
  const [busy, setBusy] = useState(false);
  const up = (k: string) => (v: any) => setF((x: any) => ({ ...x, [k]: v }));
  const save = async () => {
    setBusy(true);
    try { qc.setQueryData(KEY, await api<any>("/api/class-calendars", { ...f, skip: f.skip })); toast(f.on ? "Saved. The next run puts classes in calendars." : "Saved."); }
    catch (e) { err(e); } finally { setBusy(false); }
  };
  const setRule = (i: number, patch: any) => up("rules")(f.rules.map((r: any, j: number) => (j === i ? { ...r, ...patch } : r)));
  return (
    <Sheet title="Setup" tone="setup">
      <FieldGroup title="Who">
        <Full><Switch checked={!!f.on} onChange={up("on")} label="Keep everyone's classes in their Google Calendar" /></Full>
        <Full className="cc-checks"><Check checked={!!f.teachers} onChange={up("teachers")}>Teachers</Check><Check checked={!!f.students} onChange={up("students")}>Students</Check></Full>
        <Full className="cc-checks"><span className="u-small">From</span>
          {([[1, "Academics"], [2, "Activities"], [3, "Advisory"]] as [number, string][]).map(([t, name]) => <Check key={t} checked={(f.types || []).includes(t)}
            onChange={(v) => up("types")(v ? [...(f.types || []), t].sort() : (f.types || []).filter((x: number) => x !== t))}>{name}</Check>)}</Full>
        <Labelled label="Leave out (one email a line)" hint="People who'd rather not have them.">{(id) =>
          <TextArea id={id} rows={3} value={f.skip} onChange={up("skip")} spellCheck={false} />}</Labelled>
        <Labelled label="Last day" hint="Blank: June 30 of this school year.">{(id) =>
          <TextInput id={id} type="date" value={f.until || ""} onChange={up("until")} />}</Labelled>
      </FieldGroup>
      <FieldGroup title="Events">
        <Full><Segmented label="Each class as" value={f.mode} onChange={up("mode")}
          options={[["series", "A series each month (fast)"], ["single", "One event per meeting"]]} /></Full>
        <Labelled label="Title">{(id) => <Select id={id} value={f.title} onChange={up("title")}
          options={[["section", "The section's name in Blackbaud"], ["course", "The course"], ["course_section", "The course and section"]]} />}</Labelled>
        <Labelled label="Shown as free time" hint="Events with any of these words (in the block, title or course) don't make people look busy.">{(id) =>
          <TextInput id={id} value={(f.free_words || []).join(", ")} onChange={(v) => up("free_words")(v.split(",").map((x) => x.trim()).filter(Boolean))} />}</Labelled>
        <Full className="cc-checks">
          <Check checked={!!f.students_free} onChange={up("students_free")}>Students' classes are free time</Check>
          <Check checked={!!f.block_in_title} onChange={up("block_in_title")}>Block in the title</Check>
          <Check checked={!!f.reminders} onChange={up("reminders")}>Each person's own calendar reminders</Check>
        </Full>
        <Full><Check checked={!!f.replace_old} onChange={up("replace_old")}>Replace the events the school's old sync script made</Check>
          <p className="u-small u-muted">From this month on, in each person's calendar as Insights puts theirs in: only events the script marked as its own (hubSource "hub").</p></Full>
      </FieldGroup>
      <FieldGroup title="Checking Blackbaud">
        <Full><Segmented label="When Blackbaud's data doesn't add up" value={f.check} onChange={up("check")}
          options={[["strict", "Stop and change nothing"], ["audit", "Note it and carry on"], ["off", "Don't check"]]} />
          <p className="u-small u-muted">Insights reads each day and offering type on its own (Blackbaud can leave meetings out of bigger requests) and checks them against the rosters and the Academic Master Schedule, adding back meetings Blackbaud left out. If Blackbaud suddenly has no meetings at all, calendars are always left as they are.</p></Full>
      </FieldGroup>
      <FieldGroup title="Colours">
        <Full><Segmented label="Colour" value={f.color_by} onChange={up("color_by")}
          options={[["course", "A colour for each course"], ["one", "One colour for every class"]]} /></Full>
        {f.color_by === "one" ? <Full><Colours colors={d.colors} value={f.color || "7"} onChange={up("color")} label="Every class" /></Full> : null}
        <Full>
          <p className="u-small u-muted">Rules come first, top to bottom: an event whose block, title or course has the text, or whose course code starts with it, gets that colour (put ASB above Block 4, say). Other courses keep a colour picked from their name. A rule's own colour (your school's, like #006272) is added to each calendar as a custom label; where Google won't, the Google colour is used.</p>
          {(f.rules || []).map((r: any, i: number) => <div key={i} className="cc-rule">
            <Labelled label="Block, title or code has">{(id) => <TextInput id={id} value={r.match} onChange={(v) => setRule(i, { match: v })} />}</Labelled>
            <Labelled label="Google colour">{(id) => <span className="cc-rule-pick"><Swatch hex={d.colors.find((c: any) => c.id === r.color)?.hex || "#999"} />
              <Select id={id} value={r.color} onChange={(v) => setRule(i, { color: v })} options={d.colors.map((c: any) => [c.id, c.name] as [string, string])} /></span>}</Labelled>
            <Labelled label="Own colour (optional)">{(id) => <span className="cc-rule-pick">
              <input id={id} type="color" value={r.hex || "#006272"} onChange={(e) => setRule(i, { hex: e.target.value })} />
              {r.hex ? <><code>{r.hex}</code><Button size="small" onClick={() => setRule(i, { hex: "" })}>None</Button></> : <span className="u-small u-muted">None</span>}</span>}</Labelled>
            <Button size="small" onClick={() => up("rules")(f.rules.filter((_: any, j: number) => j !== i))}>Take out</Button>
            <span className="cc-rule-move">
              <Button size="small" disabled={i === 0} aria-label={`Move ${r.match || "rule"} up`} onClick={() => { const x = [...f.rules]; [x[i - 1], x[i]] = [x[i], x[i - 1]]; up("rules")(x); }}>Up</Button>
            </span>
          </div>)}
          <Button size="small" onClick={() => up("rules")([...(f.rules || []), { match: "", color: "7" }])}>Add a colour rule</Button>
        </Full>
      </FieldGroup>
      <div className="cc-actions"><Button variant="primary" busy={busy} onClick={save}>Save</Button></div>
    </Sheet>
  );
}

function TryOne({ d }: { d: any }) {
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const [pv, setPv] = useState<any>(null);
  const [busy, setBusy] = useState("");
  const look = async () => {
    setBusy("look");
    try { setPv(await api<any>(`/api/class-calendars/preview?email=${encodeURIComponent(email.trim())}`)); } catch (e) { err(e); } finally { setBusy(""); }
  };
  const put = async () => {
    setBusy("put");
    try {
      const v = await api<any>("/api/class-calendars/try", { email: email.trim() });
      qc.setQueryData(KEY, v);
      const r = v.result || {};
      r.error_count ? toast(r.errors?.[0]?.error || "Google refused.", { kind: "error" }) : toast(`Done: ${r.made || 0} made, ${r.changed || 0} changed, ${r.removed || 0} taken out.`);
    } catch (e) { err(e); } finally { setBusy(""); }
  };
  const color = (id: string) => d.colors.find((c: any) => c.id === id);
  return (
    <Sheet title="Try it on one person" hint="See what someone would get, read from Blackbaud now, then put it in their calendar (yours first, say), before switching it on for everyone.">
      <div className="cc-try">
        <Labelled label="School email">{(id) => <TextInput id={id} type="email" value={email} onChange={setEmail} placeholder="name@school.org"
          onKeyDown={(e) => { if (e.key === "Enter" && email.includes("@")) look(); }} />}</Labelled>
        <Button busy={busy === "look"} disabled={!email.includes("@")} onClick={look}>Show their classes</Button>
      </div>
      {pv ? pv.classes.length ? <>
        <p className="u-small u-muted">{plural(pv.classes.length, "class", "classes")} from {pv.from} to {pv.to}, as {plural(pv.events, "calendar event")}.{pv.skipped ? " They're on the leave-out list." : ""}</p>
        <ul className="cc-classes">{pv.classes.map((c: any) => <li key={c.title + c.section}>
          <Swatch hex={c.hex || color(c.color)?.hex || "#999"} name={c.hex || color(c.color)?.name} />
          <span><strong>{c.title}</strong><span className="u-small u-muted u-line">{c.times.join(", ")}{c.room ? ` · ${/^room/i.test(c.room) ? "" : "room "}${c.room}` : ""} · {plural(c.meetings, "meeting")}{c.free ? " · free time" : ""}</span></span>
        </li>)}</ul>
        <Button variant="primary" busy={busy === "put"} onClick={put}>Put these in their calendar now</Button>
      </> : <p className="u-muted">No classes in Blackbaud for {pv.email} from {pv.from} to {pv.to}.</p> : null}
    </Sheet>
  );
}
