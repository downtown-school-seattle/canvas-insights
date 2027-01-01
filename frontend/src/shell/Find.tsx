// Find (Ctrl K / ⌘K): go to a page, a student, something to do, a pinned or
// recent page, and for staff with Docket, their tasks and projects there.

import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { api, queryClient } from "../lib/api";
import { appName, boot } from "../lib/boot";
import { MAC } from "../lib/time";
import * as I from "../ui/icons";
import { NewDocketTask, hasDocket, useDocketFind } from "../ui/docket";
import { toast } from "../ui/toast";
import { recess, surprisesOn } from "../lib/surprise";
import { startLife } from "./Life";

type Item = { group: string; text: string; hint?: string; href?: string; run?: () => void | Promise<void> };

const ACTIONS: [string, string][] = [
  ["Start an arrival, exit or new staff checklist", "/transitions#new"],
  ["Start a work recovery plan", "/recovery#new"],
  ["Plan an absence or book a test", "/requests#new"],
  ["Compare Canvas with Blackbaud", "/blackbaud#rosters"],
  ["Run the Canvas check-up", "/canvas#checkup"],
  ["Give a teacher an earlier course", "/canvas#access"],
  ["See who reached an attendance line", "/attendance"],
  ["Write the course setup checklist", "/course-setup#list"],
  ["Open the course catalog", "/catalog/view"],
  ["Build next year's schedule", "/scheduler/build"],
  ["Change how Insights looks", "/me"],
];

const recentKey = () => `insights-recent:${boot().user.id}`;
function readRecent(): { href: string; text: string }[] {
  try { return JSON.parse(localStorage.getItem(recentKey()) || "[]"); } catch { return []; }
}
/** Pages call this as they open, so Find can offer them under Lately. */
export function remember(text: string) {
  try {
    const here = location.pathname + location.search;
    const list = readRecent().filter((r) => r.href !== here);
    list.unshift({ href: here, text });
    localStorage.setItem(recentKey(), JSON.stringify(list.slice(0, 8)));
  } catch { /* storage blocked */ }
}

export function Find({ open, onClose }: { open: boolean; onClose: () => void }) {
  const b = boot();
  const nav = useNavigate();
  const loc = useLocation();
  const [q, setQ] = useState("");
  const [active, setActive] = useState(0);
  const [newTask, setNewTask] = useState<string | null>(null);
  const docket = useDocketFind(q, open);
  const input = useRef<HTMLInputElement>(null);
  const students = useQuery<{ students: { id: string; name: string; email?: string; class_of?: number }[] }>({
    queryKey: ["/api/students"], enabled: open && b.nav.students, staleTime: 120_000,
  });
  const prefs = useQuery<{ pins: { href: string; text: string }[] }>({ queryKey: ["/api/prefs"], enabled: open });

  useEffect(() => { if (open) { setQ(""); setActive(0); setTimeout(() => input.current?.focus(), 0); } }, [open]);

  const go = (href: string) => {
    onClose();
    const path = href.split(/[?#]/)[0];
    const spa = Object.values(b.pages).some((p) => path === p || path.startsWith(p + "/"));
    if (spa) nav(href); else location.href = href;
  };

  const items = useMemo<Item[]>(() => {
    const t = q.trim().toLowerCase();
    const match = (s: string) => !t || t.split(/\s+/).every((w) => s.toLowerCase().includes(w));
    const out: Item[] = [];
    const here = loc.pathname + loc.search;
    const pins = prefs.data?.pins || [];
    const pinned = pins.some((p) => p.href === here);
    // Two words that do something nobody asked for (unless little surprises are off).
    if (surprisesOn() && t === "credits") out.push({ group: "Found it", text: "Who made this", hint: `Version ${b.version || ""}`.trim(), run: () => {
      toast(`${appName()} ${b.version || ""}: made at The Downtown School in Seattle, with Claude, for teachers, advisors and everyone who keeps a school running.`.replace("  ", " "),
        { action: { label: "Settings", run: () => go("/me#surprises") } });
    } });
    if (surprisesOn() && ["life", "conway", "game of life", "conway's game of life", "conways game of life"].includes(t))
      out.push({ group: "Found it", text: "Conway's Game of Life", hint: "Cells that live, die and are born, behind the page", run: () => { startLife(); } });
    if (surprisesOn() && t === "recess") out.push({ group: "Found it", text: "Recess", hint: "A new colour for this tab", run: () => { toast(recess()); } });
    if (!t && prefs.data) out.push({ group: "This page", text: pinned ? "Unpin this page" : "Pin this page to Home", hint: document.title.split(" · ")[0], run: async () => {
      const next = pinned ? pins.filter((p) => p.href !== here) : [...pins, { href: here, text: document.title.split(" · ")[0] }];
      try { await api("/api/prefs", { pins: next }); queryClient.invalidateQueries({ queryKey: ["/api/prefs"] }); toast(pinned ? "Unpinned." : "Pinned to Home."); }
      catch (e) { toast((e as Error).message, { kind: "error" }); }
    } });
    if (match("print pdf")) out.push({ group: "This page", text: "Print this page (or save it as a PDF)", run: () => { setTimeout(() => window.print(), 50); } });
    pins.filter((p) => match(p.text)).forEach((p) => out.push({ group: "Pinned", text: p.text, href: p.href }));
    const pages = [...b.nav.links.map((l) => ({ text: l.text, href: l.href })), { text: "Your settings", href: "/me" },
      ...(b.nav.docket && !b.nav.links.some((l) => l.key === "docket") ? [{ text: "Docket", href: b.nav.docket }] : [])];
    if (b.nav.settings) pages.push({ text: "Settings", href: "/settings" });
    pages.filter((p) => match(p.text)).forEach((p) => out.push({ group: "Pages", text: p.text, href: p.href }));
    if (t.length >= 2) (students.data?.students || []).filter((s) => match(s.name || "") || (s.email || "").toLowerCase().includes(t)).slice(0, 6)
      .forEach((s) => out.push({ group: "Students", text: s.name, hint: s.class_of ? `Class of ${s.class_of}` : "", href: `/students#${s.id}` }));
    docket?.tasks.forEach((k) => out.push({ group: "Docket", text: k.title, hint: [k.key, k.project, k.status_label].filter(Boolean).join(" · "), href: k.href }));
    docket?.projects.forEach((p) => out.push({ group: "Docket", text: p.name, hint: "Project", href: p.href }));
    const allowed = (h: string) => h === "/me" || pages.some((p) => h.split("#")[0].startsWith(p.href.split("#")[0]) && p.href !== "/");
    ACTIONS.filter(([x, h]) => match(x) && allowed(h)).forEach(([x, h]) => out.push({ group: "Do", text: x, href: h }));
    if (hasDocket() && (!t || match("new docket task"))) out.push({ group: "Do", text: "New Docket task", run: () => setNewTask("") });
    else if (hasDocket() && t.length >= 3) out.push({ group: "Do", text: `New Docket task: “${q.trim()}”`, run: () => setNewTask(q.trim()) });
    if (!t) readRecent().filter((r) => r.href !== here).slice(0, 5).forEach((r) => out.push({ group: "Lately", text: r.text, href: r.href }));
    return out.slice(0, 36);
  }, [q, prefs.data, students.data, docket, b, loc]);

  useEffect(() => { document.getElementById(`find-${active}`)?.scrollIntoView({ block: "nearest" }); }, [active]);

  if (newTask !== null) return <NewDocketTask title={newTask} onClose={() => setNewTask(null)} />;
  if (!open) return null;
  const choose = async (it: Item) => { if (it.run) { onClose(); await it.run(); } else if (it.href) go(it.href); };
  const kinds = ["page", ...(b.nav.students ? ["student"] : []), ...(hasDocket() ? ["task"] : [])];
  const places = `Go to a ${kinds.join(", ")} or action…`;
  let last = "";
  return (
    <>
      <div className="u-dialog-overlay" onMouseDown={onClose} />
      <div className="u-find" role="dialog" aria-modal="true" aria-label="Find">
        <div className="u-find-input">
          <I.Search size={18} />
          <input ref={input} type="search" role="combobox" aria-expanded="true" aria-controls="findList" aria-activedescendant={items[active] ? `find-${active}` : undefined}
            placeholder={places} aria-label="Find" autoComplete="off" value={q}
            onChange={(e) => { setQ(e.target.value); setActive(0); }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { e.preventDefault(); setActive(Math.min(active + 1, items.length - 1)); }
              else if (e.key === "ArrowUp") { e.preventDefault(); setActive(Math.max(active - 1, 0)); }
              else if (e.key === "Enter") { e.preventDefault(); if (items[active]) choose(items[active]); }
              else if (e.key === "Escape") { e.preventDefault(); onClose(); }
            }} />
        </div>
        <ul className="u-find-list" id="findList" role="listbox" aria-label="Choices">
          {items.map((it, i) => {
            const head = it.group !== last ? <li key={"g" + i} className="u-find-group" role="presentation">{it.group}</li> : null;
            last = it.group;
            return [head, (
              <li key={i} id={`find-${i}`} role="option" aria-selected={i === active} className="u-find-item"
                onMouseDown={(e) => { e.preventDefault(); choose(it); }} onMouseMove={() => { if (active !== i) setActive(i); }}>
                <span>{it.text}</span>{it.hint ? <span className="u-fine">{it.hint}</span> : null}
              </li>
            )];
          })}
          {!items.length ? <li className="u-empty" role="presentation">Nothing by that name.</li> : null}
        </ul>
        <div className="u-find-foot"><span>↑↓ to choose</span><span>Enter to go</span><span>Esc to close</span><span className="u-grow" /><span><kbd className="u-kbd">{MAC ? "⌘K" : "Ctrl K"}</kbd> any time</span></div>
      </div>
    </>
  );
}
