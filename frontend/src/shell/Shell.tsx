// Every new-look page sits in this: the menu bar (the same links as the
// classic pages, folded into menus when there are many), Find, the bell,
// Refresh, Copy link and Your settings; on phones a bar at the bottom.

import { useQuery } from "@tanstack/react-query";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { api, queryClient } from "../lib/api";
import { boot, type NavLink, appName } from "../lib/boot";
import { ago, MAC } from "../lib/time";
import { Button, cx, useTween } from "../ui/basics";
import * as I from "../ui/icons";
import { Menu, Popover, Tip, type MenuItem } from "../ui/overlay";
import { toast } from "../ui/toast";
import { hasDocket, useDocketBell } from "../ui/docket";
import { TaskRow, dismiss, useTasks } from "../ui/tasks";
import { YearRibbon } from "./YearRibbon";
import { Offline, useRememberPlace, useTabIndicator } from "./motion";
import { Find } from "./Find";
import { Life } from "./Life";
import { GuidePanel } from "./guides";
import { SetupWalk } from "./setupWalk";
import { applyAccent, colourOfTheDay, surprisesOn } from "../lib/surprise";

const isSpa = (href: string) => Object.values(boot().pages).some((p) => href === p || href.startsWith(p + "/"));

/** A link to anywhere in Insights: new-look pages open without reloading. */
export function AppLink({ href, children, className, ...rest }: { href: string; children: ReactNode; className?: string } & React.AnchorHTMLAttributes<HTMLAnchorElement>) {
  return isSpa(href.split(/[?#]/)[0]) ? <Link to={href} className={className} {...rest}>{children}</Link> : <a href={href} className={className} {...rest}>{children}</a>;
}

type Entry = { kind: "link"; link: NavLink } | { kind: "group"; key: string; label: string; links: NavLink[] };

function entries(links: NavLink[], groups: Record<string, string>): Entry[] {
  const fold = links.length > 6;
  const out: Entry[] = [];
  const done = new Set<string>();
  for (const l of links) {
    if (fold && l.group) {
      if (done.has(l.group)) continue;
      done.add(l.group);
      const members = links.filter((x) => x.group === l.group);
      out.push(members.length > 1 ? { kind: "group", key: l.group, label: groups[l.group] || l.group, links: members } : { kind: "link", link: members[0] });
    } else out.push({ kind: "link", link: l });
  }
  return out;
}

function Bell() {
  const b = boot();
  const [open, setOpen] = useState(false);
  const count = useQuery<{ unread: number }>({ queryKey: ["/api/inbox?count=1"], refetchInterval: 180_000, initialData: { unread: b.nav.unread }, staleTime: 60_000 });
  const list = useQuery<{ items: { subject: string; body: string; link?: string; at: string; from?: string; read?: boolean }[]; unread: number }>({
    queryKey: ["/api/inbox"], enabled: open,
  });
  useEffect(() => {
    if (open && list.data?.unread) api("/api/inbox", {}).then(() => queryClient.setQueryData(["/api/inbox?count=1"], { unread: 0 })).catch(() => {});
  }, [open, list.data?.unread]);
  const docket = useDocketBell(open);
  const n = useTween((count.data?.unread || 0) + docket.unread);
  // Insights' notices and Docket's, newest first. If one can't be read, the other still shows.
  const items = [...(list.data?.items || []).map((m) => ({ ...m, from: m.from ? `from ${m.from}` : "" })), ...docket.items.map((m) => ({ ...m, from: "Docket" }))]
    .sort((a, b) => Date.parse(b.at) - Date.parse(a.at)).slice(0, 40);
  return (
    <Popover open={open} onOpenChange={setOpen} label="Notifications" className="u-pop-inbox" trigger={
      <Button variant="quiet" icon className="u-bell" aria-label={`Notifications${n ? `: ${n} unread` : ""}`} title={hasDocket() ? "What Insights and Docket told you lately" : "What Insights told you lately"}>
        <I.Bell />{n ? <span className="u-bell-count" aria-hidden="true">{n < 10 ? n : "9+"}</span> : null}
      </Button>
    }>
      <div className="u-row between" style={{ marginBottom: 6 }}><strong>Notifications</strong><a href="/me" className="u-fine">Email settings</a></div>
      <div className="u-inbox">
        {list.error ? <p className="u-error">{(list.error as Error).message}</p> : null}
        {docket.failed ? <p className="u-error">Docket's notifications couldn't be read just now.</p> : null}
        {list.isPending || docket.loading ? <p className="u-muted">Loading…</p> :
          items.length ? items.map((m, i) => {
            const inner = <><strong className="u-small">{m.subject}</strong><span className="u-small" style={{ display: "block" }}>{m.body}</span><span className="u-fine">{ago(m.at)}{m.from ? ` · ${m.from}` : ""}</span></>;
            return m.link ? <a key={i} href={m.link} target="_top" className={"u-inbox-item" + (m.read ? "" : " unread")}>{inner}</a> : <div key={i} className={"u-inbox-item" + (m.read ? "" : " unread")}>{inner}</div>;
          }) : list.error || docket.failed ? null : <p className="u-muted">Nothing yet. When Insights tells you about something (a request, a plan, a reminder), a copy shows here.</p>}
      </div>
    </Popover>
  );
}

/** Running now: long work (builds, copies, calendar runs) going on the server, with how far each has got.
 * Shows only while something is running or has just finished. */
function RunningNow() {
  const [open, setOpen] = useState(false);
  const q = useTasks();
  const all = q.data?.tasks || [];
  if (!all.length) return null;
  const going = all.filter((t) => t.state === "running" || t.state === "queued").length;
  return (
    <Popover open={open} onOpenChange={setOpen} label="Running now" className="u-pop-tasks" trigger={
      <Button variant="quiet" icon className={"u-running" + (going ? " is-going" : "")} aria-label={going ? `Running now: ${going}` : "Running now: finished"}
        title={going ? "Long work running on the server" : "Long work that just finished"}>
        <I.Running />{going ? <span className="u-bell-count" aria-hidden="true">{going}</span> : <span className="u-running-done" aria-hidden="true">✓</span>}
      </Button>
    }>
      <div className="u-row between" style={{ marginBottom: 6 }}><strong>Running now</strong><span className="u-fine">On the server: closing Insights won't stop it</span></div>
      <div className="u-tasks">{all.map((t) => <TaskRow key={t.id} t={t} onDismiss={t.mine ? () => dismiss(t.id) : undefined} />)}</div>
    </Popover>
  );
}

function Me() {
  const b = boot();
  const setLook = async (look: "classic" | "new" | "school") => {
    try { await api("/api/prefs", { look }); location.reload(); } catch (e) { toast((e as Error).message, { kind: "error" }); }
  };
  const items: MenuItem[] = [
    { heading: b.user.name || "You" },
    { label: "Your settings", href: "/me" },
    "sep",
    { label: "Switch to the classic look", onSelect: () => setLook("classic") },
  ];
  return <Menu align="end" items={items} trigger={<button type="button" className="u-nav-link" aria-label={`${b.user.initials}: ${b.user.name || "you"}, your settings and the look`} style={{ padding: "0 4px" }}><span className="u-avatar" aria-hidden="true">{b.user.initials}</span></button>} />;
}

/** Links that don't fit move into a More menu, from the end. The bar is
 * measured with every link showing, then the ones past the edge are hidden. */
function useFit(count: number) {
  const box = useRef<HTMLDivElement>(null);
  const [shown, setShown] = useState(count);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const fit = () => {
      const kids = [...el.children] as HTMLElement[];
      const more = kids.find((k) => k.dataset.more);
      const items = kids.filter((k) => !k.dataset.more);
      items.forEach((k) => (k.style.display = ""));
      if (more) more.style.display = "";
      const total = items.reduce((s, k) => s + k.offsetWidth + 2, 0);
      let n = items.length;
      if (total > el.clientWidth) {
        const avail = el.clientWidth - (more ? more.offsetWidth + 4 : 70);
        let used = 0;
        n = 0;
        for (const k of items) { used += k.offsetWidth + 2; if (used > avail) break; n++; }
      }
      items.forEach((k, i) => (k.style.display = i < n ? "" : "none"));
      if (more) more.style.display = n < items.length ? "" : "none";
      setShown(n);
    };
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    return () => ro.disconnect();
  }, [count]);
  return { box, shown };
}

// Insights' own pages only work inside Canvas: opened on their own, in a new tab at Insights' address, they
// have no sign-in and say "Open Insights from Canvas". So a link to one of them that would open a new tab
// opens instead in Canvas (its Copy link address, which signs in as usual) or, failing that, right here.
// Files meant to be opened anywhere (the public catalog, the logo, calendar feeds, downloads) still open.
const OUTSIDE_OK = /^\/(catalog\/p\/|school\/|feed\/|static\/|api\/|lti\/|docket\/google\/)/;
function useOwnPagesStayInCanvas() {
  const navigate = useNavigate();
  useEffect(() => {
    const h = (e: MouseEvent) => {
      const a = (e.target as Element | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
      if (!a || e.defaultPrevented || e.button > 1) return;
      const newTab = a.target === "_blank" || e.metaKey || e.ctrlKey || e.shiftKey || e.button === 1;
      if (!newTab || a.hasAttribute("download")) return;
      let url: URL;
      try { url = new URL(a.href, location.href); } catch { return; }
      if (url.origin !== location.origin || OUTSIDE_OK.test(url.pathname)) return;
      e.preventDefault();
      const page = url.pathname + url.search + url.hash;
      const s = boot().nav.share;
      const shareable = s && /^\/(home|requests|students|support|recovery|eap|planner|curriculum|evals|counseling|settings|usage)(\/|$|\?|#)/.test(url.pathname);
      if (s && shareable) window.open(s.canvas + encodeURIComponent(s.launch + encodeURIComponent(page)), "_blank", "noopener");
      else if (isSpa(url.pathname)) navigate(page);
      else location.href = page;
    };
    document.addEventListener("click", h, true);
    document.addEventListener("auxclick", h, true);
    return () => { document.removeEventListener("click", h, true); document.removeEventListener("auxclick", h, true); };
  }, [navigate]);
}

// Once per page load, for people who can open Student support: start its read of every course from Home, so
// Support (and Patterns) are ready by the time they're opened. The read is kept in the server's memory, never
// in the browser.
let warmed = false;
function useWarmSupport(path: string) {
  useEffect(() => {
    const b = boot();
    if (warmed || !b.nav.links.some((l) => l.key === "support") || !/^\/(home)?$/.test(path)) return;
    warmed = true;
    const t = setTimeout(() => { queryClient.prefetchQuery({ queryKey: ["/api/support/students"], staleTime: 9 * 60_000 }); }, 2500);
    return () => clearTimeout(t);
  }, [path]);
}

export function Shell({ children }: { children: ReactNode }) {
  const b = boot();
  const loc = useLocation();
  useWarmSupport(loc.pathname);
  const navigate = useNavigate();
  const [finding, setFinding] = useState(false);
  // Five quick clicks on the wordmark: a little turn and a colour of the day.
  const clicks = useRef<number[]>([]);
  const [spin, setSpin] = useState(false);
  useEffect(() => { applyAccent(); }, []);
  const brandClick = () => {
    if (!surprisesOn()) return;
    const now = Date.now();
    clicks.current = [...clicks.current.filter((t) => now - t < 2500), now];
    if (clicks.current.length >= 5) {
      clicks.current = [];
      colourOfTheDay();
      setSpin(true);
      window.setTimeout(() => setSpin(false), 900);
    }
  };
  const list = entries(b.nav.links, b.nav.groups);
  const { box, shown } = useFit(list.length);
  const current = b.nav.links.find((l) => loc.pathname === l.href || loc.pathname.startsWith(l.href + "/"))?.key || b.page;
  const section = loc.pathname.split("/")[1] || "home";  // a new page fades in; moving within one doesn't redraw it
  useTabIndicator();
  useRememberPlace();

  useOwnPagesStayInCanvas();

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setFinding((v) => !v); }
    };
    document.addEventListener("keydown", h);
    return () => document.removeEventListener("keydown", h);
  }, []);

  const linkEl = (l: NavLink, extra?: Record<string, unknown>) => (
    <AppLink key={l.key} href={l.href} className="u-nav-link" aria-current={current === l.key ? "page" : undefined} {...extra}>{l.text}</AppLink>
  );
  const groupMenu = (e: Extract<Entry, { kind: "group" }>) => (
    <Menu key={e.key} items={e.links.map((l) => ({ label: l.text, current: current === l.key, onSelect: () => (isSpa(l.href) ? navigate(l.href) : (location.href = l.href)) }))}
      trigger={<button type="button" className={"u-nav-link" + (e.links.some((l) => l.key === current) ? " is-current" : "")}>{e.label} <span className="caret" aria-hidden="true">▾</span></button>} />
  );
  const overflow = list.slice(shown);

  const copyLink = async () => {
    const s = b.nav.share;
    if (!s) return;
    const url = s.canvas + encodeURIComponent(s.launch + encodeURIComponent(loc.pathname + loc.search + loc.hash));
    try { await navigator.clipboard.writeText(url); toast("Link copied. It opens this page inside Canvas."); }
    catch { toast("Couldn't copy. Your browser blocked it.", { kind: "error" }); }
  };

  if (b.chrome === "bare") {
    return (
      <div className="u-app bare">
        <main id="main" className="u-main wide" tabIndex={-1}>{children}</main>
        <Find open={finding} onClose={() => setFinding(false)} />
        <GuidePanel />
      </div>
    );
  }
  return (
    <div className="u-app">
      <a className="u-hide" href="#main" onFocus={(e) => e.currentTarget.classList.remove("u-hide")} onBlur={(e) => e.currentTarget.classList.add("u-hide")}>Skip to the page</a>
      <nav className="u-nav" aria-label={appName()}>
        <AppLink href="/home" className={cx("u-nav-brand", spin && "u-spin")} aria-label={`${appName()} home`} onClick={brandClick}>
          {b.brand.logo ? <img src={b.brand.logo} alt="" /> : null}<span>{b.brand.name || "Insights"}</span>
        </AppLink>
        <div className="u-nav-links" ref={box}>
          {list.map((e) => e.kind === "link" ? <span key={e.link.key}>{linkEl(e.link)}</span> : <span key={e.key}>{groupMenu(e)}</span>)}
          {(
            <span data-more="1">
              <Menu items={overflow.flatMap((e): MenuItem[] => e.kind === "link"
                ? [{ label: e.link.text, current: current === e.link.key, onSelect: () => (isSpa(e.link.href) ? navigate(e.link.href) : (location.href = e.link.href)) }]
                : [{ heading: e.label }, ...e.links.map((l) => ({ label: l.text, current: current === l.key, onSelect: () => (isSpa(l.href) ? navigate(l.href) : (location.href = l.href)) }))])}
                trigger={<button type="button" className="u-nav-link">More <span className="caret" aria-hidden="true">▾</span></button>} />
            </span>
          )}
        </div>
        <div className="u-nav-end">
          <button type="button" className="u-find-btn" onClick={() => setFinding(true)} aria-keyshortcuts="Control+K Meta+K" title={`Find (${MAC ? "⌘K" : "Ctrl K"})`}>
            <I.Search /><span className="label">{b.nav.students ? "Find a student or page" : "Go to a page"}</span><kbd className="u-kbd">{MAC ? "⌘K" : "Ctrl K"}</kbd>
          </button>
          <RunningNow />
          <Bell />
          <Tip text="Get the latest without leaving this page">
            <Button variant="quiet" icon aria-label="Refresh" onClick={() => { queryClient.invalidateQueries(); toast("Up to date."); }}><I.Refresh /></Button>
          </Tip>
          {b.nav.share ? <Tip text="Copy a link to this page that opens in Canvas"><Button variant="quiet" icon aria-label="Copy link" onClick={copyLink}><I.LinkIcon /></Button></Tip> : null}
          {b.nav.settings ? <Tip text="School settings and who can do what"><a className="u-btn quiet icon" href="/settings" aria-label="Settings"><I.Sliders /></a></Tip> : null}
          <Me />
        </div>
      </nav>
      <Life />
      <YearRibbon />
      <main id="main" className="u-main wide" tabIndex={-1}><div key={section} className="u-fade-in">{children}</div></main>
      <Offline />
      <nav className="u-tabbar" aria-label="Insights shortcuts">
        <AppLink href="/home" aria-current={current === "home" ? "page" : undefined}><I.Home />Home</AppLink>
        <button type="button" onClick={() => setFinding(true)}><I.Search size={20} />Find</button>
        {b.nav.requests ? <AppLink href="/requests" aria-current={current === "requests" ? "page" : undefined}><I.Check />Requests</AppLink> : null}
        <a href="/me"><I.Person />You</a>
      </nav>
      <Find open={finding} onClose={() => setFinding(false)} />
      <GuidePanel />
      <SetupWalk />
    </div>
  );
}
