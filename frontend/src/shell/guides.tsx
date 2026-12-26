// Guides: step-by-step help on the more involved pages, as on the classic
// pages (guides.js): a step can take you to a view, point at something on
// the page (a button's words, a pattern, or a selector) and move on by
// itself once it's done. The page's main guide starts the first time; the
// Guide menu starts any again. Where someone is in a guide is kept for the tab.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { api } from "../lib/api";
import { boot } from "../lib/boot";
import { Button } from "../ui/basics";
import { Menu } from "../ui/overlay";
import { toast } from "../ui/toast";

export type Step = { title: string; text: string; go?: string; goText?: string; target?: string | RegExp; done?: () => boolean };
export type Guide = { id: string; title: string; auto?: boolean; steps: Step[] };
type Prefs = { on: boolean; done: Record<string, string> };

const KEY = () => `insights:${boot().user.id}:guide`;
let registered: Guide[] = [];
let current: { guide: Guide; step: number; small?: boolean } | null = null;
const subs = new Set<() => void>();
const emit = () => subs.forEach((f) => f());

function save() {
  try { if (current) sessionStorage.setItem(KEY(), JSON.stringify({ id: current.guide.id, step: current.step })); else sessionStorage.removeItem(KEY()); } catch { /* blocked */ }
}
function saved(): { id: string; step: number } | null {
  try { return JSON.parse(sessionStorage.getItem(KEY()) || "null"); } catch { return null; }
}
export function startGuide(g: Guide, step = 0) {
  current = { guide: g, step };
  save();
  emit();
}

function find(target: Step["target"]): HTMLElement | null {
  if (!target) return null;
  const visible = (n: Element) => { const r = n.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  if (typeof target === "string" && /^[#.[]/.test(target)) return ([...document.querySelectorAll<HTMLElement>(target)].find(visible)) || null;
  const match = target instanceof RegExp ? (t: string) => target.test(t) : (t: string) => t.indexOf(target) === 0;
  for (const n of document.querySelectorAll<HTMLElement>("main button, main a, main summary, main h2, main h3, main label")) {
    if (visible(n) && match((n.textContent || "").trim())) return n;
  }
  return null;
}

/** A page's guides, from a component drawn once the page knows who's looking (and so which guides fit). */
export function PageGuides({ guides }: { guides: Guide[] }) { useGuides(guides); return null; }

/** A guide for students only: staff opening the same page (to help a student) don't get it. */
export function StudentGuide({ guide }: { guide: Guide }) { return boot().user.student ? <PageGuides key={guide.id} guides={[guide]} /> : null; }

/** A page's guides; the first marked auto starts the first time. */
export function useGuides(guides: Guide[]) {
  const prefs = useQuery<Prefs>({ queryKey: ["/api/guides"], staleTime: 5 * 60_000 });
  const started = useRef(false);
  useEffect(() => {
    registered = guides;
    emit();
    return () => { registered = []; emit(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    if (!prefs.data || started.current) return;
    started.current = true;
    const was = saved();
    const resume = was && guides.find((g) => g.id === was.id);
    if (resume) return startGuide(resume, was!.step);
    if (!prefs.data.on) return;
    const first = guides.find((g) => g.auto && !prefs.data!.done[g.id]);
    if (first) startGuide(first);
  }, [prefs.data, guides]);
}

function useCurrent() {
  const [, set] = useState(0);
  useEffect(() => { const f = () => set((n) => n + 1); subs.add(f); return () => { subs.delete(f); }; }, []);
  return current;
}

export function GuideMenu() {
  const qc = useQueryClient();
  const prefs = useQuery<Prefs>({ queryKey: ["/api/guides"], staleTime: 5 * 60_000 });
  useCurrent();
  if (!registered.length) return null;
  const on = prefs.data?.on !== false;
  return (
    <Menu align="end" trigger={<Button variant="quiet">Guide</Button>} items={[
      ...registered.map((g) => ({ label: g.title + (prefs.data?.done[g.id] ? "" : " (new)"), onSelect: () => startGuide(g) })),
      "sep",
      { label: on ? "Don't start guides by themselves" : "Start guides by themselves on new pages", onSelect: async () => {
        try { qc.setQueryData(["/api/guides"], await api("/api/guides", { on: !on })); qc.invalidateQueries({ queryKey: ["/api/prefs"] }); toast(on ? "Guides won't start by themselves any more. Guide still starts one whenever you like." : "Guides will start the first time you open an involved page."); }
        catch (e) { toast((e as Error).message, { kind: "error" }); }
      } },
    ]} />
  );
}

export function GuidePanel() {
  const cur = useCurrent();
  const loc = useLocation();
  const nav = useNavigate();
  const qc = useQueryClient();
  const lit = useRef<HTMLElement | null>(null);
  const [, tick] = useState(0);

  const light = (n: HTMLElement | null) => {
    if (lit.current === n) return;
    lit.current?.classList.remove("guide-target");
    lit.current = n;
    if (n) {
      n.classList.add("guide-target");
      const r = n.getBoundingClientRect();
      if (r.top < 110 || r.bottom > innerHeight - 260) n.scrollIntoView({ block: "center", behavior: "smooth" });
    }
  };
  const step = cur ? cur.guide.steps[cur.step] : null;
  // Pages redraw as people work: keep pointing at the step's target, and move on when it's done.
  useEffect(() => {
    if (!step) { light(null); return; }
    light(find(step.target));
    const t = setInterval(() => {
      if (!lit.current || !lit.current.isConnected) { lit.current = null; light(find(step.target)); }
      if (step.done && current && current.step < current.guide.steps.length - 1) {
        let ok = false;
        try { ok = !!step.done(); } catch { ok = false; }
        if (ok) { current.step += 1; save(); emit(); }
      }
      tick((n) => n + 1);
    }, 700);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step, loc.pathname]);

  if (!cur || !step) return null;
  const { guide } = cur;
  const last = cur.step === guide.steps.length - 1;
  // A page's own address counts only for itself; a view's includes what's under it (a build under Build).
  const goPath = step.go ? step.go.split("?")[0] : "";
  const here = loc.pathname.replace(/\/$/, "");
  const there = !step.go || here === goPath || (goPath.split("/").length > 2 && here.startsWith(goPath + "/")) || (goPath.endsWith("/build") && here.includes("/run/"));
  const go = (n: number) => { if (!current) return; current.step = Math.max(0, Math.min(guide.steps.length - 1, n)); save(); light(null); emit(); };
  const stop = async (finished: boolean) => {
    current = null; save(); light(null); emit();
    try { qc.setQueryData(["/api/guides"], await api("/api/guides", { done: guide.id })); } catch { /* the guide still closed */ }
    toast(finished ? "Guide finished. Start it again any time from Guide at the top of the page."
      : "This guide won't start by itself again. Guide, at the top of the page, starts it whenever you like.");
  };
  // Every guide off, from the guide itself: where people are when they want it gone.
  const allOff = async () => {
    current = null; save(); light(null); emit();
    try {
      qc.setQueryData(["/api/guides"], await api("/api/guides", { on: false, done: guide.id }));
      qc.invalidateQueries({ queryKey: ["/api/prefs"] });
      toast("Guides won't start by themselves any more. Turn them back on in Your settings, under Guides.");
    } catch (e) { toast((e as Error).message, { kind: "error" }); }
  };
  return (
    <aside className={"guide-panel" + (cur.small ? " small" : "")} role="dialog" aria-label={`Guide: ${guide.title}`} aria-live="polite">
      <div className="guide-top">
        <span className="guide-kicker">Guide: {guide.title}</span>
        <span>
          <button type="button" className="guide-close" aria-label={cur.small ? "Show the guide" : "Make the guide smaller"} aria-expanded={!cur.small}
            onClick={() => { if (current) { current.small = !current.small; emit(); } }}>{cur.small ? "▴" : "▾"}</button>
          <button type="button" className="guide-close" aria-label="Stop the guide" onClick={() => stop(false)}>×</button>
        </span>
      </div>
      <div className="guide-dots" aria-hidden="true">{guide.steps.map((_, i) => <span key={i} className={i === cur.step ? "on" : i < cur.step ? "past" : ""} />)}</div>
      <p className="guide-step">Step {cur.step + 1} of {guide.steps.length}</p>
      <h2 className="guide-title">{step.title}</h2>
      <p className="guide-text">{step.text}</p>
      {step.go && !there ? <p><Button onClick={() => nav(step.go! + (step.go!.includes("?") ? "" : location.search.replace(/[?&]panel=[^&]*/, "")))}>{step.goText || "Take me there"}</Button></p> : null}
      {step.done ? <p className="guide-hint">This moves on by itself once it's done.</p> : null}
      <div className="guide-foot">
        <Button variant="quiet" disabled={cur.step === 0} onClick={() => go(cur.step - 1)}>Back</Button>
        <Button variant="primary" onClick={() => (last ? stop(true) : go(cur.step + 1))}>{last ? "Finish" : "Next"}</Button>
      </div>
      <p className="guide-off"><Button variant="quiet" size="small" onClick={allOff}>Don't start guides by themselves</Button></p>
    </aside>
  );
}
