// Requests: planned absences, test accommodation bookings and schedule
// changes. The same as the classic page (requests.js), with each view at its
// own address and an absence or a change opening beside the list.

import { Who } from "../../ui/mark";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router";
import { api, queryClient } from "../../lib/api";
import { useStored } from "../../lib/state";
import { remember } from "../../shell/Find";
import { Asked, FullHeading, State } from "../../ui/asked";
import { Button, Loading, Notice, PageHead, Select, Sheet, Tag } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { usePanel, WithPanel } from "../../ui/panel";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import { AbsencePanel, ChangePanel } from "./Panels";
import { AbsenceForm, BookingForm, ChangeForm } from "./Forms";
import { BookingBadge, CHANGE_CLASS, CHANGE_STATUS, CourseBadge, MeCtx, addDays, bookingTime, dates, day, localDue, plural, todayIn, useMe, type Me } from "./util";
import "./requests.css";
import { appName } from "../../lib/boot";

export const LISTS = ["/api/requests"];

export default function Requests() {
  const q = useQuery<Me>({ queryKey: ["/api/requests/me"], staleTime: 120_000 });
  useEffect(() => { document.title = `Requests · ${appName()}`; remember("Requests"); }, []);
  if (q.isPending) return <><PageHead title="Requests" /><Loading label="Loading your courses from Canvas…" /></>;
  if (q.error) return <><PageHead title="Requests" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  return <MeCtx.Provider value={q.data!}><Frame /></MeCtx.Provider>;
}

function tabsFor(me: Me): [string, string][] {
  const t: [string, string][] = [];
  const seesAll = me.admin || !!(me.sees_all && (me.sees_all.absences || me.sees_all.bookings));
  if (me.student_courses.length) t.push(["mine", "My requests"]);
  if (me.teacher_courses.length) t.push(["teaching", "My classes"]);
  if (me.changes?.on && (me.changes.registrar || me.changes.advisor || me.teacher_courses.length)) t.push(["changes", "Schedule changes"]);
  if (seesAll) t.push(["all", "Whole school"]);
  return t;
}

function Frame() {
  const me = useMe();
  const loc = useLocation();
  const nav = useNavigate();
  const [panel, , close] = usePanel();
  const tabs = tabsFor(me);
  const first = tabs[0]?.[0] || "mine";
  // Links from before (/requests#absence/abc) land in the right place.
  useEffect(() => {
    const h = loc.hash.slice(1);
    if (!h) return;
    const [top, id] = h.split("/");
    if (top === "absence" && id && id !== "new") nav(`/requests/${me.student_courses.length && !me.teacher_courses.length ? "mine" : first}?panel=absence:${id}`, { replace: true });
    else if (top === "change" && id && id !== "new") nav(`/requests/${me.teacher_courses.length || me.changes?.registrar || me.changes?.advisor ? "changes" : "mine"}?panel=change:${id}`, { replace: true });
    else if (id === "new") nav(`/requests/${top}/new`, { replace: true });
    else nav(`/requests/${top}`, { replace: true });
  }, [loc.hash, nav, me, first]);
  const sub = loc.pathname.replace(/^\/requests\/?/, "").split("/")[0] || first;
  if (!tabs.length && !(me.changes?.on && (me.changes.registrar || me.changes.advisor))) {
    return <><PageHead title="Requests" /><Notice>You don't have any current classes in Canvas.</Notice></>;
  }
  const panelNode = panel?.startsWith("absence:") ? <AbsencePanel key={panel} id={panel.slice(8)} onClose={close} />
    : panel?.startsWith("change:") ? <ChangePanel key={panel} id={panel.slice(7)} onClose={close} /> : null;

  return (
    <WithPanel panel={panelNode}>
      <PageHead kicker={me.student_courses.length && !me.teacher_courses.length ? "Your requests" : "Requests"} title={(tabs.find((t) => t[0] === sub) || [, "Requests"])[1]} />
      {tabs.length > 1 ? (
        <nav className="u-tabs" aria-label="Requests">
          {tabs.map(([k, t]) => <Link key={k} to={`/requests/${k}`} aria-current={sub === k ? "page" : undefined}>{t}</Link>)}
        </nav>
      ) : null}
      <Routes>
        <Route index element={<Navigate to={`/requests/${first}`} replace />} />
        <Route path="mine" element={<Mine />} />
        <Route path="teaching" element={<Teaching />} />
        <Route path="changes" element={<Changes />} />
        <Route path="all" element={<All />} />
        <Route path="booking/new" element={<BookingForm />} />
        <Route path="absence/new" element={<AbsenceForm />} />
        <Route path="change/new" element={<ChangeForm />} />
        <Route path="*" element={<Navigate to={`/requests/${first}`} replace />} />
      </Routes>
      <p className="u-fine rq-foot">Your courses, teachers and assignments come from Canvas. Requests are kept by Insights so teachers can approve them; grades and submissions are never stored.</p>
    </WithPanel>
  );
}

function useLists() {
  return useQuery<any>({ queryKey: LISTS, refetchInterval: 90_000 });
}

/** A row that opens an absence or a change beside the list. */
function Row({ to, children, current }: { to: string; children: React.ReactNode; current?: boolean }) {
  const [, open] = usePanel();
  return <li><button type="button" className={"rq-row" + (current ? " current" : "")} aria-current={current || undefined} onClick={() => open(to)}>{children}</button></li>;
}

function AbsenceRows({ list, who }: { list: any[]; who: string }) {
  const [panel] = usePanel();
  if (!list.length) return <p className="u-empty">{who === "mine" ? "No planned absences." : "No planned absences in your classes."}</p>;
  return (
    <ul className="rq-list">
      {list.slice().sort((a, b) => (a.start < b.start ? -1 : 1)).map((a) => {
        const waiting = a.courses.filter((c: any) => c.status !== "approved").length;
        return (
          <Row key={a.id} to={`absence:${a.id}`} current={panel === `absence:${a.id}`}>
            <span className="rq-main"><strong>{who === "mine" ? dates(a.start, a.end) : a.student_name}</strong>
              <span className="u-muted u-small">{who === "mine" ? a.reasons.join(", ") : `${dates(a.start, a.end)}, ${a.reasons.join(", ")}`}</span></span>
            <span className="rq-courses">{a.courses.map((c: any) => <span key={c.course_id} className="rq-course"><span>{c.name}</span> <CourseBadge c={c} /></span>)}</span>
            <span className="rq-side u-small">{waiting ? `${plural(waiting, "class", "classes")} waiting` : "All approved"}</span>
          </Row>
        );
      })}
    </ul>
  );
}

function BookingRows({ list, who }: { list: any[]; who: string }) {
  const confirm = useConfirm();
  const [busy, setBusy] = useState("");
  const [times, setTimes] = useState<Record<string, string>>({});
  if (!list.length) return <p className="u-empty">{who === "mine" ? "No test accommodations booked." : "No accommodated tests coming up in your classes."}</p>;
  const act = async (id: string, path: string, body: unknown, done: string) => {
    setBusy(id);
    try { await api(path, body); toast(done); await queryClient.invalidateQueries({ queryKey: LISTS }); }
    catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  return (
    <ul className="rq-list">
      {list.slice().sort((a, b) => (a.date + a.start < b.date + b.start ? -1 : 1)).map((b) => (
        <li key={b.id} className={"rq-row static" + (b.status === "cancelled" ? " cancelled" : "")}>
          <span className="rq-main"><strong>{day(b.date)}, {bookingTime(b)}</strong>
            <span className="u-muted u-small">{who === "mine" ? "" : `${b.student_name}: `}{b.course_name}{b.assessment?.name ? `, ${b.assessment.name}` : ""}</span>
            {b.custom_request ? <span className="u-muted u-small">Student's note: {b.custom_request}</span> : null}
            {b.accommodations_from === "unread" && who !== "mine" ? <span className="u-muted u-small">Chosen by the student before Insights had read differentiation tags: check they're on file.</span> : null}
          </span>
          <span className="rq-courses">{b.accommodations.map((a: string) => <Tag key={a}>{a}</Tag>)}</span>
          <span className="rq-side">
            <BookingBadge b={b} />
            {b.status === "needs_time" && who === "teaching" ? (
              <span className="u-row" style={{ gap: 4 }}>
                <input type="time" step={300} className="u-input" style={{ width: 120 }} aria-label="Start time" value={times[b.id] || ""} onChange={(e) => setTimes({ ...times, [b.id]: e.target.value })} />
                <Button size="small" busy={busy === b.id} disabled={!times[b.id]} onClick={() => act(b.id, `/api/requests/bookings/${b.id}/schedule`, { start: times[b.id] }, "Time set. The student has been told.")}>Set time</Button>
              </span>
            ) : null}
            {b.status !== "cancelled" && who !== "all" ? (
              <Button variant="quiet" size="small" busy={busy === b.id} onClick={async () => {
                if (await confirm({ title: "Cancel this booking?", body: "The calendar invite is cancelled too.", yes: "Cancel the booking", no: "Keep it", danger: true }))
                  act(b.id, `/api/requests/bookings/${b.id}/cancel`, {}, "Cancelled.");
              }}>Cancel</Button>
            ) : null}
          </span>
        </li>
      ))}
    </ul>
  );
}

function changeWhat(d: any) { return [...d.drops.map((x: any) => `Drop ${x.name}`), ...d.adds.map((x: any) => `Add ${x.name}`)].join(", "); }

function ChangeRows({ list, who }: { list: any[]; who: string }) {
  const me = useMe();
  const [panel] = usePanel();
  if (!list.length) return <p className="u-empty">{who === "registrar" ? "Nothing here." : "No schedule changes."}</p>;
  return (
    <ul className="rq-list">
      {list.map((d) => (
        <Row key={d.id} to={`change:${d.id}`} current={panel === `change:${d.id}`}>
          <span className="rq-main"><strong>{who === "mine" ? changeWhat(d) : d.student_name}</strong>
            <span className="u-muted u-small">{who === "mine" ? "" : `${changeWhat(d)}. `}Asked {day(localDue(d.created_at, me.options.timezone))}</span></span>
          <span className="rq-side"><State kind={CHANGE_CLASS[d.status]}>{CHANGE_STATUS[d.status] || d.status}</State></span>
        </Row>
      ))}
    </ul>
  );
}

function Mine() {
  const q = useLists();
  if (q.isPending) return <Loading />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const d = q.data;
  const ch = d.changes || {};
  return (
    <>
      <div className="u-row" style={{ marginBottom: 16 }}>
        <Link className="u-btn primary" to="/requests/booking/new">Book test accommodations</Link>
        <Link className="u-btn primary" to="/requests/absence/new">Plan an absence</Link>
        {ch.on ? <Link className="u-btn" to="/requests/change/new">Ask for a schedule change</Link> : null}
      </div>
      <Sheet title="Test accommodations" flush><BookingRows list={d.mine.bookings} who="mine" /></Sheet>
      <Sheet title="Planned absences" flush><AbsenceRows list={d.mine.absences} who="mine" /></Sheet>
      {ch.on && ch.mine?.length ? <Sheet title="Schedule changes" flush><ChangeRows list={ch.mine} who="mine" /></Sheet> : null}
    </>
  );
}

function Teaching() {
  const q = useLists();
  if (q.isPending) return <Loading />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const d = q.data;
  const block = d.teaching || {};
  const abs = block.absences || [], books = block.bookings || [];
  const waiting = abs.filter((a: any) => a.courses.some((c: any) => c.status === "pending" && d.teaching.course_ids.includes(c.course_id)));
  const upcoming = books.filter((b: any) => b.status !== "cancelled" && b.date >= d.today);
  const needsTime = upcoming.filter((b: any) => b.status === "needs_time");
  return (
    <>
      <Asked lede="Plans and bookings waiting for you. Everything for your classes is below." none="Nothing is waiting for you."
        items={[waiting.length ? { key: "a", title: "Approve absence plans", sub: plural(waiting.length, "plan"), body: <AbsenceRows list={waiting} who="teaching" /> } : null,
          needsTime.length ? { key: "b", title: "Set a time for accommodated tests", sub: plural(needsTime.length, "booking"), body: <BookingRows list={needsTime} who="teaching" /> } : null].filter(Boolean) as any} />
      <FullHeading>Everything for your classes</FullHeading>
      <Sheet title="Accommodated tests" flush><BookingRows list={books.filter((b: any) => b.date >= d.today || b.status === "needs_time")} who="teaching" /></Sheet>
      <Sheet title="Planned absences" flush><AbsenceRows list={abs} who="teaching" /></Sheet>
    </>
  );
}

function Changes() {
  const q = useLists();
  if (q.isPending) return <Loading />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const ch = q.data.changes || {};
  const waitingOnMe = (ch.approving || []).filter((d: any) => d.status === "waiting" && d.relation.some((r: string) => r.startsWith("part:") && d.approvals[r.slice(5)].status === "waiting"));
  const reg = ch.registrar || [];
  const ready = reg.filter((d: any) => d.status === "ready"), open = reg.filter((d: any) => d.status === "waiting");
  const finished = [...reg, ...(ch.approving || [])].filter((d: any, i: number, a: any[]) => !["waiting", "ready"].includes(d.status) && a.findIndex((x) => x.id === d.id) === i);
  return (
    <>
      <Asked none="No schedule changes are waiting for you." items={[
        waitingOnMe.length ? { key: "a", title: "Approve or decline", sub: plural(waitingOnMe.length, "schedule change"), body: <ChangeRows list={waitingOnMe} who="approver" /> } : null,
        ready.length ? { key: "r", title: "Make in Blackbaud", sub: "every approval is in; mark each done here after, and Courses & rosters picks it up in Canvas at its next compare", body: <ChangeRows list={ready} who="registrar" /> } : null,
      ].filter(Boolean) as any} />
      <FullHeading>Everything else</FullHeading>
      {ch.registrar && open.length ? <Sheet title="Still waiting for approvals" flush><ChangeRows list={open} who="registrar" /></Sheet> : null}
      {finished.length ? <Sheet title="Finished in the last two weeks" flush><ChangeRows list={finished} who="registrar" /></Sheet> : null}
      {!open.length && !finished.length ? <p className="u-muted">Nothing else right now.</p> : null}
    </>
  );
}

// --- The whole school: filter, sort, clean up ------------------------------------------

type AllRow = { key: string; type: "absence" | "booking"; id: string; date: string; end: string; student: string; cls?: number; created: string; status: string; what: string; teachers: string; detail: string; start: string };

function All() {
  const me = useMe();
  const tz = me.options.timezone;
  const [since, setSince] = useStored("rq-all-since", "30");
  const [show, setShow] = useStored("rq-all-show", "both");
  const [status, setStatus] = useStored("rq-all-status", "");
  const [cls, setCls] = useStored("rq-all-cls", "");
  const [whenF, setWhen] = useStored("rq-all-when", "upcoming");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [panel, open] = usePanel();
  const confirm = useConfirm();
  const today = todayIn(tz);
  const [y, m] = today.split("-").map(Number);
  const from = since === "30" ? addDays(today, -30) : since === "year" ? `${m >= 7 ? y : y - 1}-07-01` : "2000-01-01";
  const q = useQuery<any>({ queryKey: [`/api/requests/all?since=${from}`], refetchInterval: 120_000 });
  const rows = useMemo<AllRow[]>(() => {
    const d = q.data;
    if (!d) return [];
    const out: AllRow[] = [];
    for (const a of d.absences || []) {
      const waiting = a.courses.filter((c: any) => c.status === "pending").length;
      const changes = a.courses.some((c: any) => c.status === "changes");
      out.push({ key: `absence:${a.id}`, type: "absence", id: a.id, date: a.start, end: a.end, start: "", student: a.student_name, cls: a.class_of, created: a.created_at,
        status: a.status === "cancelled" ? "cancelled" : changes ? "changes" : waiting ? "pending" : "approved",
        what: a.courses.map((c: any) => c.name).join(", "), teachers: a.courses.flatMap((c: any) => c.teacher_names || []).join(", "), detail: a.reasons.join(", ") });
    }
    for (const b of d.bookings || []) {
      out.push({ key: `booking:${b.id}`, type: "booking", id: b.id, date: b.date, end: b.date, start: b.start || "", student: b.student_name, cls: b.class_of, created: b.created_at, status: b.status,
        what: b.course_name + (b.assessment?.name ? `, ${b.assessment.name}` : ""), teachers: (b.teacher_names || []).join(", "), detail: `${b.accommodations.join(", ")}, ${bookingTime(b)}` });
    }
    return out;
  }, [q.data]);
  if (q.isPending) return <Loading label="Loading every request…" />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const d = q.data;
  const hasAbs = !!d.absences, hasBook = !!d.bookings;
  const years = [...new Set(rows.map((r) => r.cls).filter(Boolean))].sort() as number[];
  const shown = rows.filter((r) => (show === "both" || r.type === show) && (!status || r.status === status) && (!cls || String(r.cls) === cls)
    && (whenF === "all" || (whenF === "upcoming" ? r.end >= today : r.end < today)));
  const statusOpts: [string, string][] = [["", "Any status"]];
  if (show !== "booking" && hasAbs) statusOpts.push(["pending", "Waiting for a teacher"], ["changes", "Changes asked for"], ["approved", "Approved"]);
  if (show !== "absence" && hasBook) statusOpts.push(["scheduled", "Booked"], ["needs_time", "Needs a time"]);
  statusOpts.push(["cancelled", "Cancelled"]);
  const visibleKeys = new Set(shown.map((r) => r.key));
  const sel = [...picked].filter((k) => visibleKeys.has(k));
  const STATUS_WORDS: Record<string, string> = { pending: "Waiting", changes: "Changes asked for", approved: "Approved", cancelled: "Cancelled", scheduled: "Booked", needs_time: "Needs a time" };
  const del = async () => {
    if (!(await confirm({ title: `Delete ${plural(sel.length, "request")} for good?`, body: "Students and teachers won't see them any more, and booked tests' calendar invites are cancelled. This can't be undone.", yes: "Delete", danger: true }))) return;
    const pick = sel.map((k) => k.split(":"));
    try {
      await api("/api/requests/delete", { absences: pick.filter((p) => p[0] === "absence").map((p) => p[1]), bookings: pick.filter((p) => p[0] === "booking").map((p) => p[1]) });
      toast(`Deleted ${plural(sel.length, "request")}.`);
      setPicked(new Set());
      await queryClient.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/requests") });
    } catch (e) { toast((e as Error).message, { kind: "error" }); }
  };
  return (
    <>
      <p className="rq-lede">
        {hasBook ? <><strong>{plural(rows.filter((r) => r.type === "booking" && r.status !== "cancelled" && r.date >= today).length, "accommodated test")}</strong> coming up{hasAbs ? " and " : ""}</> : null}
        {hasAbs ? <><strong>{plural(rows.filter((r) => r.type === "absence").length, "planned absence")}</strong>{since === "30" ? " from the last 30 days" : ""}</> : null} across the school.
      </p>
      <Sheet flush>
        <DataTable id="rq-all" rows={shown} rowKey={(r) => r.key} noun={["request", "requests"]}
          findText={(r) => `${r.student} ${r.what} ${r.teachers} ${r.detail}`} findLabel="Search students, classes, teachers"
          selected={panel?.startsWith("absence:") ? panel : null}
          onOpen={(r) => { if (r.type === "absence") open(`absence:${r.id}`); }}
          rowClass={(r) => (r.status === "cancelled" ? "rq-cancelled" : undefined)}
          tools={<>
            {hasAbs && hasBook ? <Select auto value={show} onChange={(v) => { setShow(v); setStatus(""); }} aria-label="Show" options={[["both", "Absences and tests"], ["absence", "Planned absences"], ["booking", "Accommodated tests"]]} /> : null}
            <Select auto value={whenF} onChange={setWhen} aria-label="When" options={[["upcoming", "Now and coming up"], ["past", "Over"], ["all", "Any time"]]} />
            <Select auto value={status} onChange={setStatus} aria-label="Status" options={statusOpts} />
            {years.length ? <Select auto value={cls} onChange={setCls} aria-label="Class of" options={[["", "Every class year"], ...years.map((y) => [String(y), `Class of ${y}`] as [string, string])]} /> : null}
            <Select auto value={since} onChange={setSince} aria-label="Going back" options={[["30", "From the last 30 days"], ["year", "This school year"], ["all", "Everything kept"]]} />
          </>}
          empty="Nothing matches. Try another filter or go back further."
          columns={[
            ...(d.can_delete ? [{ key: "pick", label: <input type="checkbox" aria-label="Select all shown" checked={!!shown.length && shown.every((r) => picked.has(r.key))}
              onChange={(e) => setPicked(e.target.checked ? new Set([...picked, ...shown.map((r) => r.key)]) : new Set([...picked].filter((k) => !visibleKeys.has(k))))} />,
              className: "pick", render: (r: AllRow) => <input type="checkbox" aria-label={`Select ${r.student}, ${day(r.date)}`} checked={picked.has(r.key)}
                onChange={(e) => { const n = new Set(picked); if (e.target.checked) n.add(r.key); else n.delete(r.key); setPicked(n); }} /> }] : []),
            { key: "when", label: "When", sort: (r: AllRow) => r.date + r.start, render: (r: AllRow) => <span className="u-nowrap"><Tag tone={r.type === "absence" ? "ink" : "amber"}>{r.type === "absence" ? "Absence" : "Test"}</Tag> {r.type === "absence" ? dates(r.date, r.end) : day(r.date)}</span> },
            { key: "student", label: "Student", rowHeader: true, sort: (r: AllRow) => r.student, render: (r: AllRow) => <Who name={r.student} tone={undefined}><Hl>{r.student}</Hl>{r.cls ? <span className="u-fine"> {r.cls}</span> : null}</Who> },
            { key: "what", label: "What", render: (r: AllRow) => <><Hl>{r.what}</Hl><span className="u-fine" style={{ display: "block" }}>{r.detail}</span></> },
            { key: "status", label: "Status", sort: (r: AllRow) => r.status, render: (r: AllRow) => <State kind={r.status}>{STATUS_WORDS[r.status] || r.status}</State> },
            { key: "made", label: "Asked", sort: (r: AllRow) => r.created || "", render: (r: AllRow) => <span className="u-fine">{r.created ? day(localDue(r.created, tz)) : ""}</span> },
          ]} />
      </Sheet>
      {sel.length ? (
        <div className="u-savebar" role="region" aria-label="Selected requests">
          <span className="u-grow">{plural(sel.length, "request")} selected</span>
          <Button variant="quiet" onClick={() => setPicked(new Set())}>Clear</Button>
          <Button variant="danger" onClick={del}>Delete {plural(sel.length, "request")}</Button>
        </div>
      ) : null}
      <p className="u-fine">Open a planned absence to see its plan beside the list.</p>
    </>
  );
}
