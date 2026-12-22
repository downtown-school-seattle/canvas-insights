// Your settings: appearance, where Insights opens, the summary email and
// guides, in one place. As the classic page (prefs.js).

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { api } from "../../lib/api";
import { boot } from "../../lib/boot";
import { remember } from "../../shell/Find";
import { Button, Field, Loading, Notice, PageHead, Select, Sheet } from "../../ui/basics";
import { toast } from "../../ui/toast";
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
  useEffect(() => { document.title = "Your settings · Insights"; remember("Your settings"); }, []);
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
        <Sheet title="Where Insights opens" hint="When you open Insights from Canvas (unless you were somewhere else in the last half hour, which it takes you back to).">
          <Field label="Start on" htmlFor="prStart"><Select id="prStart" className="me-pick" value={p.start} onChange={(v) => save({ start: v })} options={pages.map((l) => [l.href, l.text] as [string, string])} /></Field>
        </Sheet>
        {!p.student ? <Sheet title="Email">
          <Field label="Summary email of what's waiting for you" htmlFor="prDigest"><Select id="prDigest" className="me-pick" value={p.digest} onChange={async (v) => {
            try { await api("/api/home/summary", { digest: v }); qc.setQueryData(["/api/prefs"], { ...p, digest: v }); toast("Saved."); }
            catch (e) { toast((e as Error).message, { kind: "error" }); }
          }} options={[["daily", "When something's new or due soon, and Mondays"], ["weekly", "Mondays only"], ["off", "Never"]]} /></Field>
        </Sheet> : null}
        <Sheet title="Guides">
          <label className="check"><input type="checkbox" checked={!p.guides_off} onChange={async (e) => {
            const on = e.target.checked;
            try { await api("/api/guides", { on }); qc.setQueryData(["/api/prefs"], { ...p, guides_off: !on }); toast("Saved."); }
            catch (err) { toast((err as Error).message, { kind: "error" }); }
          }} /> Start step-by-step guides the first time I open an involved page</label>
          <p><Button variant="quiet" onClick={async () => {
            try { await api("/api/guides", { again: true }); toast("Every guide will start again."); } catch (e) { toast((e as Error).message, { kind: "error" }); }
          }}>Show every guide again</Button></p>
        </Sheet>
      </div>
    </div>
  );
}
