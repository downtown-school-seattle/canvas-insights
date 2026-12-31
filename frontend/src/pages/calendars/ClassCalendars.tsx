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
  const q = useQuery<any>({ queryKey: KEY });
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
      toast(v.started ? "Started. This page shows the result when it's done." : "Asked for: the next scheduled run does it.");
    } catch (e) { err(e); } finally { setBusy(""); }
  };
  return (
    <Sheet title="Where it stands" hint="The job checks Blackbaud every 20 minutes in the school day and only changes the calendars of people whose classes changed. Each night it checks every calendar, putting back classes someone deleted or edited.">
      <Figures>
        <Figure value={d.people} label="people" />
        <Figure value={d.events} label="class events" />
        <Figure value={d.with_errors} label="with a problem" hot={d.with_errors > 0} />
      </Figures>
      {s.at ? <p className="cc-last">
        Last run {when(s.at)}: {MODES[s.mode] || s.mode}{s.email ? ` (${s.email})` : ""}, {plural(s.worked || 0, "person", "people")} updated
        {" "}({s.made || 0} made, {s.changed || 0} changed, {s.removed || 0} taken out) in {s.seconds ?? "?"} seconds{s.tasks > 1 ? `, split ${s.tasks} ways` : ""}.
        {" "}{s.ok === false ? <Tag tone="red">{s.error ? "Failed" : plural(s.error_count || 0, "problem")}</Tag> : <Tag tone="green">OK</Tag>}
      </p> : <p className="u-muted">No run yet.</p>}
      {s.error ? <Notice tone="error">{s.error}</Notice> : null}
      {(s.errors || []).length ? <ul className="cc-errors">{s.errors.slice(0, 8).map((e: any) => <li key={e.email}><strong>{e.email}</strong>: {e.error}</li>)}</ul> : null}
      {d.asked?.mode ? <p className="u-small u-muted">Waiting to run: {MODES[d.asked.mode] || d.asked.mode}, asked {when(d.asked.at)}.</p> : null}
      <div className="cc-actions">
        <Button busy={busy === "changes"} disabled={!d.config.on} onClick={() => ask("changes")}>Check for changes now</Button>
        <Button busy={busy === "full"} disabled={!d.config.on} onClick={() => ask("full")}>Check every calendar now</Button>
        <Button busy={busy === "remove"} onClick={() => ask("remove")}>Take the classes out…</Button>
      </div>
    </Sheet>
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
        <Labelled label="Leave out (one email a line)" hint="People who'd rather not have them.">{(id) =>
          <TextArea id={id} rows={3} value={f.skip} onChange={up("skip")} spellCheck={false} />}</Labelled>
        <Labelled label="Last day" hint="Blank: June 30 of this school year.">{(id) =>
          <TextInput id={id} type="date" value={f.until || ""} onChange={up("until")} />}</Labelled>
      </FieldGroup>
      <FieldGroup title="Events">
        <Full><Segmented label="Each class as" value={f.mode} onChange={up("mode")}
          options={[["series", "A series each month (fast)"], ["single", "One event per meeting"]]} /></Full>
        <Labelled label="Title">{(id) => <Select id={id} value={f.title} onChange={up("title")}
          options={[["course", "The course"], ["course_section", "The course and section"]]} />}</Labelled>
        <Full className="cc-checks">
          <Check checked={!!f.block_in_title} onChange={up("block_in_title")}>Block in the title</Check>
          <Check checked={!!f.reminders} onChange={up("reminders")}>Each person's own calendar reminders</Check>
        </Full>
      </FieldGroup>
      <FieldGroup title="Colours">
        <Full><Segmented label="Colour" value={f.color_by} onChange={up("color_by")}
          options={[["course", "A colour for each course"], ["one", "One colour for every class"]]} /></Full>
        {f.color_by === "one" ? <Full><Colours colors={d.colors} value={f.color || "7"} onChange={up("color")} label="Every class" /></Full> : null}
        <Full>
          <p className="u-small u-muted">Rules come first: a course whose name has the text, or whose code starts with it, gets that colour (MATH, Science, Spanish...). Other courses keep a colour picked from their name.</p>
          {(f.rules || []).map((r: any, i: number) => <div key={i} className="cc-rule">
            <Labelled label="Name or code has">{(id) => <TextInput id={id} value={r.match} onChange={(v) => setRule(i, { match: v })} />}</Labelled>
            <Labelled label="Colour">{(id) => <span className="cc-rule-pick"><Swatch hex={d.colors.find((c: any) => c.id === r.color)?.hex || "#999"} />
              <Select id={id} value={r.color} onChange={(v) => setRule(i, { color: v })} options={d.colors.map((c: any) => [c.id, c.name] as [string, string])} /></span>}</Labelled>
            <Button size="small" onClick={() => up("rules")(f.rules.filter((_: any, j: number) => j !== i))}>Take out</Button>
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
          <Swatch hex={color(c.color)?.hex || "#999"} name={color(c.color)?.name} />
          <span><strong>{c.title}</strong><span className="u-small u-muted u-line">{c.times.join(", ")}{c.room ? ` · room ${c.room}` : ""} · {plural(c.meetings, "meeting")}</span></span>
        </li>)}</ul>
        <Button variant="primary" busy={busy === "put"} onClick={put}>Put these in their calendar now</Button>
      </> : <p className="u-muted">No classes in Blackbaud for {pv.email} from {pv.from} to {pv.to}.</p> : null}
    </Sheet>
  );
}
