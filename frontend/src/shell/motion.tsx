// Small pieces of state and motion for every page: the tab underline that
// slides to the tab chosen, a note while the connection is down (changes
// wait for it), and remembering the last page someone was working on.

import { useEffect, useState } from "react";
import { useLocation } from "react-router";
import { boot, appName } from "../lib/boot";

/** Slide each tab row's underline to its current tab. */
export function useTabIndicator() {
  const loc = useLocation();
  useEffect(() => {
    const place = () => document.querySelectorAll<HTMLElement>(".u-tabs").forEach((nav) => {
      const cur = nav.querySelector<HTMLElement>(":scope > [aria-current='page'], :scope > [aria-selected='true']");
      if (!cur) { nav.classList.remove("u-ti"); return; }
      nav.style.setProperty("--ti-left", `${cur.offsetLeft + 10}px`);
      nav.style.setProperty("--ti-w", `${Math.max(0, cur.offsetWidth - 20)}px`);
      nav.classList.add("u-ti");
    });
    place();
    const main = document.getElementById("main");
    const mo = new MutationObserver(() => requestAnimationFrame(place));
    if (main) mo.observe(main, { childList: true, subtree: true, attributes: true, attributeFilter: ["aria-current", "aria-selected"] });
    window.addEventListener("resize", place);
    return () => { mo.disconnect(); window.removeEventListener("resize", place); };
  }, [loc.pathname, loc.search]);
}

/** While the browser is offline, say so: changes wait and go when it's back (lib/api.ts). */
export function Offline() {
  const [off, setOff] = useState(typeof navigator !== "undefined" && navigator.onLine === false);
  useEffect(() => {
    const on = () => setOff(false), down = () => setOff(true);
    window.addEventListener("online", on); window.addEventListener("offline", down);
    return () => { window.removeEventListener("online", on); window.removeEventListener("offline", down); };
  }, []);
  return off ? <div className="u-offline" role="status">You're offline. Changes will be sent when you're back online.</div> : null;
}

const LAST = () => `insights:${boot().user.id}:last-place`;
export type Place = { href: string; title: string; at: number };

/** Keep where someone last was (not Home), with the page's title, for Home's "Pick up where you left off". */
export function useRememberPlace() {
  const loc = useLocation();
  useEffect(() => {
    if (loc.pathname === "/home" || loc.pathname === "/") return;
    const t = setTimeout(() => {
      const title = (document.title || "").replace(new RegExp(` · ${appName().replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}$`), "");
      try { localStorage.setItem(LAST(), JSON.stringify({ href: loc.pathname + loc.search, title, at: Date.now() })); } catch { /* blocked */ }
    }, 1200);  // after the page has set its title
    return () => clearTimeout(t);
  }, [loc.pathname, loc.search]);
}

export function lastPlace(): Place | null {
  try {
    const p = JSON.parse(localStorage.getItem(LAST()) || "null") as Place | null;
    return p && Date.now() - p.at < 3 * 86400000 && p.title ? p : null;
  } catch { return null; }
}
