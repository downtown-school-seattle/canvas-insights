// Your settings: appearance, where Insights opens, the summary email and
// guides, in one place. As the classic page (prefs.js).

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { boot, appName } from "../../lib/boot";
import { remember } from "../../shell/Find";
import { Button, Field, Labelled, Loading, Notice, PageHead, Select, Sheet, TextInput } from "../../ui/basics";
import { toast } from "../../ui/toast";
import PhotoPicker from "../signatures/PhotoPicker";
import "./me.css";

type Opt = [string, string, string?, string?];

function Choice({ name, label, options, value, onPick }: { name: string; label: string; options: Opt[]; value: string; onPick: (v: string) => void }) {
  return (
    <fieldset className="field pref-set">
      <legend>{label}</legend>
      <div className="pref-options">{options.map(([v, t, hint, swatch]) => (
        <label key={v} className={v === value ? "pref-option is-on" : "pref-option"}>
          <input type="radio" name={name} value={v} checked={v === value} onChange={() => onPick(v)} />
          {swatch ? <span className={`pref-swatch pref-${swatch}`} aria-hidden="true"><span /><span /><span /></span> : null}
          <span className="pref-text"><strong>{t}</strong>{hint ? <span className="block fine">{hint}</span> : null}</span>
        </label>
      ))}</div>
    </fieldset>
  );
}

export default function Me() {
  const qc = useQueryClient();
  const q = useQuery<any>({ queryKey: ["/api/prefs"] });
  useEffect(() => { document.title = `Your settings · ${appName()}`; remember("Your settings"); }, []);
  const b = boot();
  if (q.isPending) return <><PageHead title="Your settings" /><Loading /></>;
  if (q.error) return <><PageHead title="Your settings" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const p = q.data;
  const save = async (change: Record<string, unknown>, said = "Saved.") => {
    try {
      const out = await api<any>("/api/prefs", change);
      const root = document.documentElement;
      root.dataset.theme = out.theme; root.dataset.text = out.text; root.dataset.density = out.density;
      qc.setQueryData(["/api/prefs"], { ...p, ...out });
      toast(said);
      return out;
    } catch (e) { toast((e as Error).message, { kind: "error" }); return null; }
  };
  const pages = b.nav.links.filter((l, i, all) => l.href.startsWith("/") && all.findIndex((x) => x.href === l.href) === i);
  return (
    <div className="me-page">
      <PageHead title="Your settings" />
      <div className="u-stack">
        <Sheet title="How Insights looks" hint="Inside Canvas, light matches the page around it.">
          <Choice name="theme" label="Colours" value={p.theme} onPick={(v) => save({ theme: v })} options={[
            ["light", "Light", "Like Canvas", "light"], ["dark", "Dark", "Easier on the eyes at night", "dark"], ["system", "Same as my device", "Light or dark, following your computer or phone", "system"]]} />
          <Choice name="text" label="Text size" value={p.text} onPick={(v) => save({ text: v })} options={[["normal", "Normal"], ["large", "Large", "About an eighth bigger"], ["larger", "Larger", "A quarter bigger"]]} />
          <Choice name="density" label="Lists and tables" value={p.density} onPick={(v) => save({ density: v })} options={[["comfortable", "Comfortable", "More room around each row"], ["compact", "Compact", "More rows on the screen at once"]]} />
          <Choice name="look" label="Pages" value={p.look} options={[["school", "The school's choice"], ["new", "The new look", "Details open beside the list; pages keep themselves current"], ["classic", "The classic look", "How Insights looked before"]]}
            onPick={async (v) => { if (await save({ look: v }, "Saved. Opening this page in that look…")) setTimeout(() => location.reload(), 700); }} />
        </Sheet>
        {!p.student ? <Sheet id="surprises" title="Little surprises" hint="Now and then: a mark on the year strip for day 100 and the last days before breaks, a word that does something in Find, a lighter line when you finish something. Never a sound, and never in the way.">
          <Choice name="surprises" label="Show them" value={p.surprises} onPick={async (v) => { if (await save({ surprises: v }, v === "off" ? "Saved. No more surprises." : "Saved.")) setTimeout(() => location.reload(), 700); }}
            options={[["on", "On"], ["off", "Off", "Just the work"]]} />
        </Sheet> : null}
        <Sheet title="Where Insights opens" hint="When you open Insights from Canvas (unless you were somewhere else in the last half hour, which it takes you back to).">
          <Field label="Start on" htmlFor="prStart"><Select id="prStart" className="me-pick" value={p.start} onChange={(v) => save({ start: v })} options={pages.map((l) => [l.href, l.text] as [string, string])} /></Field>
        </Sheet>
        {!p.student ? <Sheet title="Email">
          <Field label="Summary email of what's waiting for you" htmlFor="prDigest"><Select id="prDigest" className="me-pick" value={p.digest} onChange={async (v) => {
            try { await api("/api/home/summary", { digest: v }); qc.setQueryData(["/api/prefs"], { ...p, digest: v }); toast("Saved."); }
            catch (e) { toast((e as Error).message, { kind: "error" }); }
          }} options={[["daily", "When something's new or due soon, and Mondays"], ["weekly", "Mondays only"], ["off", "Never"]]} /></Field>
        </Sheet> : null}
        {!p.student ? <SlackChoice /> : null}
        {!p.student ? <MySignature /> : null}
        <CalendarLink />
        <Sheet title="Guides" hint={p.student
          ? "The first time you plan next year, ask for something on Requests, or open a plan made for you, a short guide shows you around. Guide, at the top of those pages, starts it again."
          : "A few involved pages (the Scheduler, your Scope & sequence course page, starting an academic support or work recovery plan) can walk you through them, step by step. Guide, at the top of those pages, starts one any time."}>
          <label className="check"><input type="checkbox" checked={!p.guides_off} onChange={async (e) => {
            const on = e.target.checked;
            try { qc.setQueryData(["/api/guides"], await api("/api/guides", { on })); qc.setQueryData(["/api/prefs"], { ...p, guides_off: !on }); toast("Saved."); }
            catch (err) { toast((err as Error).message, { kind: "error" }); }
          }} /> Start a page's guide by itself the first time I open it</label>
          <p><Button variant="quiet" onClick={async () => {
            try { qc.setQueryData(["/api/guides"], await api("/api/guides", { again: true })); toast("Every guide will start again, the next time you open its page."); } catch (e) { toast((e as Error).message, { kind: "error" }); }
          }}>Show every guide again</Button></p>
        </Sheet>
      </div>
    </div>
  );
}

/** A private address for Google Calendar (or any calendar app) with this person's Insights dates. */
function CalendarLink() {
  const qc = useQueryClient();
  const q = useQuery<any>({ queryKey: ["/api/feed"], retry: false });
  if (q.isPending || q.error) return null;   // switched off for the school, or not available
  const f = q.data;
  const send = async (body: Record<string, unknown>, said: string) => {
    // The link comes back only when it's made (Insights keeps just its hash), so keep showing it for this visit.
    try { const got = await api<any>("/api/feed", body); qc.setQueryData(["/api/feed"], (prev: any) => ({ ...got, url: got.url || (got.on ? prev?.url || "" : "") })); toast(said); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
  };
  const copy = async () => {
    try { await navigator.clipboard.writeText(f.url); toast("Link copied."); }
    catch { toast("Select the link and copy it.", { kind: "error" }); }
  };
  const google = f.url ? "https://calendar.google.com/calendar/r?cid=" + encodeURIComponent(f.url.replace(/^https:/, "webcal:")) : "";
  return (
    <Sheet title="Calendar link" hint={f.student
      ? "Your accommodated tests, what's due and the school's dates, in Google Calendar or any calendar app. Calendar apps check the link every few hours, so changes show up later than in Insights."
      : "Your Insights dates in Google Calendar or any calendar app: accommodated tests, students away from your classes, what's due and the school's dates. Calendar apps check the link every few hours, so changes show up later than in Insights."}>
      {f.on ? <>
        {f.url ? <>
          <div className="me-feed"><input className="u-input me-feed-url" readOnly value={f.url} aria-label="Your calendar link" onFocus={(e) => e.currentTarget.select()} />
            <Button onClick={copy}>Copy link</Button>
            <a className="u-btn" href={google} target="_blank" rel="noopener noreferrer">Add to Google Calendar</a></div>
          <p className="u-fine">Add it to your calendar now: Insights keeps no copy of the link, so it can't show it again. Anyone with it can see what's in it, so keep it to yourself.</p>
        </> : <p className="u-small">Your calendar link is on. Insights keeps no copy of it, so it can't show it again: if you need it, make a new one (the old one stops working).</p>}
        <p className="u-fine">It pauses if you don't open Insights for {f.active_days || 60} days, and starts again when you do.</p>
        <fieldset className="field me-feed-parts"><legend>In the calendar</legend>
          {f.choices.map((c: any) => <label key={c.key} className="check"><input type="checkbox" checked={f.parts.includes(c.key)}
            onChange={(e) => send({ parts: e.target.checked ? [...f.parts, c.key] : f.parts.filter((x: string) => x !== c.key) }, "Saved.")} /> {c.label}
            {c.key === "docket" ? <span className="u-fine"> (their names show to anyone who can see that calendar)</span> : null}
            {c.key === "tests" && f.invites && !f.student ? <span className="u-fine"> (the school already sends these as invitations)</span> : null}</label>)}
          {!f.student ? <label className="check me-feed-names"><input type="checkbox" checked={f.names} onChange={(e) => send({ names: e.target.checked }, "Saved.")} /> Show students' names
            <span className="u-fine"> When this is off, the calendar says "a student" and the class; the names are in Insights.</span></label> : null}
        </fieldset>
        <p className="me-feed-actions">
          <Button variant="quiet" onClick={() => send({ action: "new" }, "New link made. The old one has stopped working.")}>Make a new link</Button>
          <Button variant="quiet" onClick={() => send({ action: "off" }, "Calendar link turned off.")}>Turn the link off</Button>
        </p>
      </> : <p><Button onClick={() => send({ action: "make" }, "Calendar link made.")}>Make my calendar link</Button></p>}
    </Sheet>
  );
}

/** Slack messages, once the school has connected Slack. */
function SlackChoice() {
  const qc = useQueryClient();
  const q = useQuery<any>({ queryKey: ["/api/slack/me"], retry: false });
  if (q.isPending || q.error) return null;
  const s = q.data;
  const pick = async (choice: string) => {
    try { qc.setQueryData(["/api/slack/me"], await api<any>("/api/slack/me", { choice })); toast("Saved."); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
  };
  return (
    <Sheet title="Slack" hint="What reaches your notification bell, as a message from Insights in Slack. The summary email follows its own setting above.">
      {!s.found && s.choice !== "off" ? <Notice tone="warn">Slack has no one with your email ({s.email || "not known yet"}), so these still come by email. If your Slack account uses another address, ask whoever looks after Slack.</Notice> : null}
      <Choice name="slack" label={s.team ? `Messages in ${s.team}` : "Messages in Slack"} value={s.choice} onPick={pick} options={[
        ["both", "Slack and email", "A Slack message as well as the email (or Canvas message)"],
        ["slack", "Slack instead of email", "Email only if Slack can't reach you"],
        ["off", "No Slack"]]} />
    </Sheet>
  );
}


// Your email signature: the fields the school asks people to fill in themselves (insights/signatures.py), and how
// yours looks. Shown once the school has designed signatures.
function MySignature() {
  const q = useQuery<any>({ queryKey: ["/api/signatures/me"] });
  const qc = useQueryClient();
  const [vals, setVals] = useState<Record<string, string> | null>(null);
  const [stamp, setStamp] = useState(Date.now());
  const [busy, setBusy] = useState(false);
  if (q.isPending || q.error || !q.data?.designed) return null;
  const v = vals ?? q.data.values ?? {};
  const save = async () => {
    setBusy(true);
    try { await api("/api/signatures/me", { values: v }); toast("Saved. Your signature changes in Gmail at the next update."); setStamp(Date.now()); }
    catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
  };
  return (
    <Sheet id="signature" title="Your email signature" hint="Made from the school's template with your details from Google; the school updates it in Gmail for you.">
      {q.data.uses_photo ? <PhotoPicker photo={q.data.photo} label="Your photo" onDone={(view) => { qc.setQueryData(["/api/signatures/me"], view); setStamp(Date.now()); }} /> : null}
      <div className="me-sig-fields">{q.data.fields.map((f: any) => <Labelled key={f.key} label={f.label} hint={f.hint}>{(id) =>
        <TextInput id={id} value={v[f.key] || ""} onChange={(x) => setVals({ ...v, [f.key]: x })} />}</Labelled>)}</div>
      {q.data.fields.length ? <p><Button busy={busy} onClick={save}>Save</Button></p> : null}
      <iframe title="Your signature" sandbox="" className="me-sig-frame" src={`/api/signatures/preview?v=${stamp}`} />
    </Sheet>
  );
}
