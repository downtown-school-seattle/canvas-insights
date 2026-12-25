// Home: what's waiting for this person, then the parts of Insights they use.
// The same as the classic page (home.js), keeping itself current, with
// cards put away at once (and back with Undo).

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api } from "../../lib/api";
import { boot, appName } from "../../lib/boot";
import { MAC, shortDate } from "../../lib/time";
import { AppLink, } from "../../shell/Shell";
import { remember } from "../../shell/Find";
import { lastPlace } from "../../shell/motion";
import { Button, Loading, Notice, PageHead, Tag, plural } from "../../ui/basics";
import { DocketWeek } from "../../ui/docket";
import { Menu } from "../../ui/overlay";
import { toast } from "../../ui/toast";
import "./home.css";
import { OnceLine } from "../../ui/surprise";

const AREA: Record<string, string> = { setup_course: "Course setup", rollover: "Course rollover", attendance: "Class attendance", setup: "Setup", canvas: "Canvas tools",
  transitions: "Arrivals & exits", requests: "Requests", recovery: "Work recovery", counseling: "College counseling", eap: "Academic support", evals: "Course evaluations",
  planner: "4-year plan", disclosures: "AI use disclosures", curriculum: "Scope & sequence", blackbaud: "Courses & rosters", records: "Academic records" };

type Item = { key: string; sig: string; area: string; kind?: string; title: string; detail?: string; href?: string; due?: string; urgent?: boolean; new?: boolean;
  away?: { why: string; until?: string } };
type HomeData = { me: { name: string; student: boolean }; today: string; items: Item[]; put_away: Item[]; tools: { key: string; title: string; text: string; href: string }[];
  pins: { href: string; text: string }[]; news: { sig: string; entries: { title: string; text: string }[] } | null; guide: boolean; attendance?: boolean; workload?: boolean;
  day?: Day | null };
type Test = { time: string; name: string; course: string; what: string; second: boolean; href: string };
type Due = { name: string; course: string };
type Period = { start: string; end: string; block: string; room: string; course: string; teaching: boolean;
  away: { name: string; href: string }[]; tests: Test[]; due: Due[] };
type Day = { away: { name: string; classes: string[]; until: string; href: string }[]; tests: Test[];
  due: Due[]; marks: { name: string; kind: string }[]; periods?: Period[];
  times?: { read_at: string; error: string; stale: boolean; known: boolean } | null };

const KEY = ["/api/home"];

export default function Home() {
  const qc = useQueryClient();
  const q = useQuery<HomeData>({ queryKey: KEY, refetchInterval: 90_000 });
  // A card marked New stays New for this visit, even after a quiet refresh has recorded it as seen.
  const newOnes = useRef(new Set<string>());
  const [gone, setGone] = useState<Record<string, string>>({});
  const [leaving, setLeaving] = useState<Record<string, string>>({});
  // While a card folds away, the list holds still, even if fresh data arrives meanwhile.
  const [frozen, setFrozen] = useState<Item[] | null>(null);
  const place = lastPlace();
  const [guideGone, setGuideGone] = useState(false);
  const [newsGone, setNewsGone] = useState(false);
  const watched = useRef(false);
  const timesAsked = useRef(false);
  const first = (boot().user.name || "").split(" ")[0];

  useEffect(() => { document.title = `Home · ${appName()}`; remember("Home"); }, []);
  useEffect(() => { q.data?.items.forEach((i) => { if (i.new) newOnes.current.add(i.sig); }); }, [q.data]);

  // Then, quietly, check what teachers approved against Canvas and fresh reads that might add cards.
  useEffect(() => {
    const d = q.data;
    if (!d || watched.current || d.me.student) return;
    watched.current = true;
    const again = (o: any) => { if (o && (o.flagged || (o.read && o.new))) qc.invalidateQueries({ queryKey: KEY }); };
    api("/api/watch/check", {}).then(again).catch(() => {});
    if (d.workload) api("/api/workload/read", { if_stale: true }).catch(() => {});
    if (d.attendance) api("/api/class-attendance/refresh", {}).then(again).catch(() => {});
    if (d.tools.some((t) => t.key === "blackbaud")) api("/api/rosters/check", {}).then(again).catch(() => {});
  }, [q.data, qc]);

  // Class times from Blackbaud: read again when they're a few hours old (the page never waits on it).
  useEffect(() => {
    const t = q.data?.day?.times;
    if (!t || !t.stale || timesAsked.current) return;
    timesAsked.current = true;
    api("/api/periods/read", {}).then((o: any) => { if (o?.read) qc.invalidateQueries({ queryKey: KEY }); }).catch(() => {});
  }, [q.data, qc]);

  if (q.isPending) return <><PageHead kicker={boot().school} title={first ? `Hi, ${first}` : appName()} /><Loading /></>;
  if (q.error) return <><PageHead title="Home" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data!;
  const id = (i: Item) => `${i.key}|${i.sig}`;
  const items = frozen ?? d.items.filter((i) => !gone[id(i)]);

  const putAway = async (i: Item, why: string, extra: Record<string, string> = {}) => {
    const words = ({ done: "Marked done", snooze: extra.for === "week" ? "Snoozed for a week" : "Snoozed until tomorrow", not_mine: "Marked not yours" } as Record<string, string>)[why];
    // The card shows it's done (a check for Done), then folds away.
    setFrozen(items);
    setLeaving((l) => ({ ...l, [id(i)]: why }));
    const still = typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;
    setTimeout(() => { setGone((g) => ({ ...g, [id(i)]: why })); setLeaving((l) => { const n = { ...l }; delete n[id(i)]; return n; }); setFrozen(null); }, still ? 0 : 760);
    try {
      await api("/api/home/triage", { key: i.key, sig: i.sig, why, ...extra });
      toast(`${words}: ${i.title}.`, { undo: async () => {
        setGone((g) => { const n = { ...g }; delete n[id(i)]; return n; });
        try { await api("/api/home/triage", { restore: i.key }); qc.invalidateQueries({ queryKey: KEY }); } catch (e) { toast((e as Error).message, { kind: "error" }); }
      } });
      qc.invalidateQueries({ queryKey: KEY });
    } catch (e) {
      setGone((g) => { const n = { ...g }; delete n[id(i)]; return n; });
      toast((e as Error).message, { kind: "error" });
    }
  };
  const bringBack = async (i: Item) => {
    try { await api("/api/home/triage", { restore: i.key }); setGone((g) => { const n = { ...g }; delete n[id(i)]; return n; }); await qc.invalidateQueries({ queryKey: KEY }); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
  };

  const date = new Date(d.today + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
  const dueToday = items.filter((i) => i.due && i.due <= d.today).length;
  const urgent = items.filter((i) => i.urgent).length;

  return (
    <div className="hm">
      <PageHead kicker={boot().school} title={first ? `Hi, ${first}` : appName()} />
      <div className="hm-today" role="status">
        <span className="hm-date">{date}</span>
        {dueToday ? <Tag tone="amber">{dueToday} due today{items.some((i) => i.due && i.due < d.today) ? " or before" : ""}</Tag> : null}
        {urgent ? <Tag tone="ink">{urgent} need you soon</Tag> : null}
        {!dueToday && !urgent ? <span className="u-muted u-small">{items.length ? `${plural(items.length, "thing")} waiting, nothing due today` : <OnceLine id={`clear-${d.today}`} text="Nothing waiting. Enjoy it while it lasts." plain="Nothing waiting" />}</span> : null}
      </div>

      {place ? <p className="hm-resume"><span className="u-fine">Pick up where you left off</span> <AppLink href={place.href} className="hm-pin">{place.title}</AppLink></p> : null}

      {d.pins.length ? (
        <nav className="hm-pins" aria-label="Pinned">
          <span className="u-fine">Pinned</span>
          {d.pins.map((p) => <AppLink key={p.href} href={p.href} className="hm-pin">{p.text}</AppLink>)}
        </nav>
      ) : null}

      {d.guide && !guideGone ? (
        <section className="hm-guide" aria-labelledby="hmGuide">
          <h2 id="hmGuide" className="u-section-h">New to {appName()}?</h2>
          <ul>
            {(d.me.student ? [
              ["Anything a teacher, advisor or counselor needs from you", " shows up under Waiting for you."],
              ["Requests", ": plan an absence ahead of time, or book a time for a test with accommodations."],
              ["Your 4-year plan", ": see your credits, plan next year, and send it to your advisor to approve."],
            ] : [
              ["Waiting for you", " lists what needs you now: absences to approve, test times, work recovery, letters. Each one links straight to it."],
              ["You hear about something new once", ", as a Canvas message, and in a summary email when something's new or due soon. Choose how often in Your settings."],
              ["Find a student or page", ` with the box at the top (or ${MAC ? "⌘K" : "Ctrl K"}): it goes anywhere you can.`],
            ]).map(([b, rest]) => <li key={b}><strong>{b}</strong>{rest}</li>)}
          </ul>
          <Button onClick={() => { setGuideGone(true); api("/api/home/guide", {}).catch(() => {}); }}>Got it</Button>
        </section>
      ) : d.news && !newsGone ? (
        <section className="hm-news" aria-labelledby="hmNews">
          <div className="u-row between"><h2 id="hmNews" className="u-section-h">New in Insights</h2>
            <Button variant="quiet" size="small" onClick={() => { setNewsGone(true); api("/api/home/news", { sig: d.news!.sig }).catch(() => {}); }}>Got it</Button></div>
          <ul>{d.news.entries.map((e) => <li key={e.title}><strong>{e.title}</strong>{e.text ? `: ${e.text}` : ""}</li>)}</ul>
        </section>
      ) : null}

      <div className="hm-grid">
      {d.day ? <DaySheet day={d.day} date={date} student={d.me.student} today={d.today} /> : null}
      <section aria-labelledby="hmWaiting" className="hm-waiting">
        <h2 id="hmWaiting" className="u-section-h">{items.length ? "Waiting for you" : "All clear"}</h2>
        {items.length ? (
          <ul className="hm-cards">
            {items.map((i) => (
              <li key={id(i)} className={"hm-card" + (i.urgent ? " urgent" : "") + (leaving[id(i)] ? ` leaving${leaving[id(i)] === "done" ? " done" : ""}` : "")}>
                <AppLink href={i.href || "/home"} className="hm-card-link">
                  <span className="hm-area">{AREA[i.area] || ""}{i.new || newOnes.current.has(i.sig) ? <Tag tone="mark">New</Tag> : null}</span>
                  <strong className="hm-title">{i.title}</strong>
                  {i.detail ? <span className="hm-detail">{i.detail}</span> : null}
                  {i.due ? <span className={"hm-due" + (i.due <= d.today ? " now" : "")}>Due {shortDate(i.due + "T12:00:00")}</span> : null}
                </AppLink>
                <Menu align="end" items={[
                  { label: "Done", onSelect: () => putAway(i, "done") },
                  { label: "Snooze until tomorrow", onSelect: () => putAway(i, "snooze", { for: "day" }) },
                  { label: "Snooze for a week", onSelect: () => putAway(i, "snooze", { for: "week" }) },
                  { label: "Not mine", onSelect: () => putAway(i, "not_mine") },
                ]} trigger={<button type="button" className="hm-more" aria-label={`Put away: ${i.title}`} title="Done, snooze, or not yours">⋯</button>} />
              </li>
            ))}
          </ul>
        ) : (
          <div className="hm-clear">
            <span aria-hidden="true">✓</span>
            <p>{d.me.student ? "When a teacher, an advisor or a counselor needs something from you, it shows up here." : "Nothing needs you right now. Requests to approve, plans to fill in and letters to write show up here as they come in."}</p>
          </div>
        )}
        {d.put_away.length ? (
          <details className="hm-away">
            <summary>{d.put_away.length} put away</summary>
            <ul>{d.put_away.map((i) => (
              <li key={i.key}>
                <AppLink href={i.href || "/home"}>{i.title}</AppLink>
                <span className="u-muted u-small"> {({ done: "done", snooze: "snoozed", not_mine: "not yours" } as Record<string, string>)[i.away?.why || ""] || ""}{i.away?.until ? ` until ${shortDate(i.away.until + "T12:00:00")}` : ""}</span>
                <Button variant="quiet" size="small" onClick={() => bringBack(i)}>Bring back</Button>
              </li>
            ))}</ul>
          </details>
        ) : null}
      </section>
      </div>

      <DocketWeek />

      <section aria-labelledby="hmOpen">
        <h2 id="hmOpen" className="u-section-h">Open</h2>
        <ul className="hm-tools">
          {d.tools.map((t) => (
            <li key={t.key}><AppLink href={t.href} className="hm-tool"><strong>{t.title}</strong><span>{t.text}</span></AppLink></li>
          ))}
        </ul>
      </section>
      <p className="u-fine hm-foot">Email, guides, colours and text size: <a href="/me">Your settings</a>. Press <kbd className="u-kbd">{MAC ? "⌘K" : "Ctrl K"}</kbd> to jump anywhere.</p>
    </div>
  );
}

const clock = (t: string) => {
  if (!t) return "Time to choose";
  const [h, m] = t.split(":").map(Number);
  return new Date(2000, 0, 1, h, m).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
};

/** Today on one sheet: what's marked, your classes at their times (from Blackbaud) with who's away and
 * any accommodated test under each, then whatever doesn't belong to a class. */
function DaySheet({ day, date, student, today }: { day: Day; date: string; student: boolean; today: string }) {
  const periods = day.periods ?? [];
  const nothing = !periods.length && !day.away.length && !day.tests.length && !day.due.length && !day.marks.length;
  const now = new Date();
  const nowHM = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
  const where = (p: Period) => [p.block ? (/^block/i.test(p.block) ? p.block : `Block ${p.block}`) : "", p.room ? `Room ${p.room}` : ""].filter(Boolean).join(", ");
  return (
    <section className="hm-day" aria-labelledby="hmDay">
      <h2 id="hmDay" className="hm-day-h"><span className="hm-day-label">Today</span>{date}</h2>
      {day.marks.length ? <p className="hm-day-marks">{day.marks.map((m) => <span key={m.name} className={`hm-mark k-${m.kind}`}>{m.name}</span>)}</p> : null}
      {nothing ? <p className="hm-day-quiet">{student ? "Nothing on for you in Insights today." : "A quiet day: no one is away from your classes, no accommodated tests, and nothing due."}</p> : null}
      {periods.length ? <div className="hm-day-part">
        <h3>Your classes</h3>
        <ol className="hm-periods">{periods.map((p, i) => {
          const state = p.end && p.end <= nowHM ? "past" : p.start && p.start <= nowHM ? "now" : "";
          return (
            <li key={i} className={state} aria-current={state === "now" ? "time" : undefined}>
              <span className="hm-time">{clock(p.start)}<span className="hm-until">{p.end ? clock(p.end) : ""}</span></span>
              <div className="hm-period">
                <span className="hm-course">{p.course}{state === "now" ? <span className="hm-now">Now</span> : null}</span>
                {where(p) ? <span className="u-fine">{where(p)}</span> : null}
                {p.away.length ? <span className="hm-note">Away: {p.away.map((a, k) => <span key={a.href}>{k ? ", " : ""}<AppLink href={a.href}>{a.name}</AppLink></span>)}</span> : null}
                {p.tests.map((t, k) => <span key={"t" + k} className="hm-note">Accommodated test{student ? "" : ": "}{student ? "" : <AppLink href={t.href}>{t.name}</AppLink>} at {clock(t.time)}{t.what ? `, ${t.what}` : ""}{t.second ? " (second sitting)" : ""}</span>)}
                {p.due.map((x, k) => <span key={"d" + k} className="hm-note">Due: {x.name}</span>)}
              </div>
            </li>
          );
        })}</ol>
      </div> : null}
      {day.away.length ? <div className="hm-day-part">
        <h3>{student ? "You're away" : periods.length ? `Also away (${day.away.length})` : `Away from your classes (${day.away.length})`}</h3>
        <ul>{day.away.map((a) => <li key={a.href}><AppLink href={a.href}>{student ? a.classes.join(", ") || "Planned absence" : a.name}</AppLink>
          <span className="u-fine"> {!student && a.classes.length ? `${a.classes.join(", ")}. ` : ""}{a.until > today ? `Back after ${shortDate(a.until + "T12:00:00")}` : "Back tomorrow"}</span></li>)}</ul>
      </div> : null}
      {day.tests.length ? <div className="hm-day-part">
        <h3>{periods.length ? "Other accommodated tests" : "Accommodated tests"}</h3>
        <ol className="hm-times">{day.tests.map((t, i) => <li key={i} className={t.time && t.time < nowHM ? "past" : ""}>
          <span className="hm-time">{clock(t.time)}</span>
          <span><AppLink href={t.href}>{student ? t.course : t.name}</AppLink><span className="u-fine"> {student ? t.what : [t.course, t.what].filter(Boolean).join(", ")}{t.second ? " (second sitting)" : ""}</span></span>
        </li>)}</ol>
      </div> : null}
      {day.due.length ? <div className="hm-day-part">
        <h3>{periods.length ? "Also due today" : "Due today"}</h3>
        <ul>{day.due.map((x, i) => <li key={i}>{x.name}<span className="u-fine"> {x.course}</span></li>)}</ul>
      </div> : null}
      {day.times?.error && !periods.length ? <p className="u-fine hm-day-src">Class times couldn't be read from Blackbaud: {day.times.error}</p> : null}
      {periods.length && day.times?.read_at ? <p className="u-fine hm-day-src">Class times from Blackbaud.</p> : null}
    </section>
  );
}
