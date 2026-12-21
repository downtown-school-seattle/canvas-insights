// Asking for something: test accommodations, a planned absence, a schedule
// change. The same forms and checks as the classic page.

import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { api, queryClient } from "../../lib/api";
import { useUnsavedGuard } from "../../lib/state";
import { Button, Labelled, Notice, Select, Sheet, TextArea, TextInput } from "../../ui/basics";
import { toast } from "../../ui/toast";
import { LISTS } from "./Requests";
import { Kind, dates, day, localDue, safeUrl, todayIn, useMe, when } from "./util";

function Problems({ list }: { list: string[] }) {
  return list.length ? <Notice tone="error">{list.join(" ")}</Notice> : null;
}

export function BookingForm() {
  const me = useMe();
  const o = me.options;
  const tz = o.timezone;
  const nav = useNavigate();
  const mineAcc = o.mine || { state: "off" as const, accommodations: o.accommodations };
  const accList = mineAcc.state === "off" ? o.accommodations : mineAcc.accommodations;
  const [course, setCourse] = useState("");
  const [items, setItems] = useState<any[] | null>(null);
  const [assess, setAssess] = useState("");
  const [other, setOther] = useState("");
  const [date, setDate] = useState("");
  const [acc, setAcc] = useState<string[]>(mineAcc.state === "tags" ? accList : []);
  const [start, setStart] = useState<string | null>(null);
  const [second, setSecond] = useState("");
  const [custom, setCustom] = useState("");
  const [note, setNote] = useState("");
  const [problems, setProblems] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const touched = !!(course || date || note || custom);
  useUnsavedGuard(touched && !busy);

  const pickCourse = async (v: string) => {
    setCourse(v); setAssess(""); setItems(null);
    if (!v) return;
    try { setItems((await api<{ items: any[] }>(`/api/requests/assessments?course=${v}`)).items); } catch { setItems([]); }
  };
  const best = useMemo(() => {
    let b = [o.test_minutes];
    for (const [name, blocks] of Object.entries(o.blocks)) if (acc.includes(name) && blocks.reduce((x, y) => x + y) > b.reduce((x, y) => x + y)) b = blocks;
    return b;
  }, [acc, o]);
  const split = best.length > 1 && !!start;
  const later = useMemo(() => {
    if (!split || !start) return [];
    const [h, m] = start.split(":").map(Number);
    const earliest = h * 60 + m + best[0] + o.min_gap_minutes;
    return o.start_times.filter((t) => { const [th, tm] = t.time.split(":").map(Number); return th * 60 + tm >= earliest; });
  }, [split, start, best, o]);
  const secondValue = later.some((t) => t.time === second) ? second : later[0]?.time || "";
  const minutes = best.reduce((x, y) => x + y);

  if (mineAcc.state === "tags" && !accList.length) {
    return <Sheet title="Book test accommodations"><Notice>There are no test accommodations on file for you. If you think that's wrong, talk to the academic support team; once they're added in Canvas, you can book here.</Notice><Link className="u-btn quiet" to="/requests/mine">Back</Link></Sheet>;
  }
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const p: string[] = [];
    if (!course) p.push("Choose a class.");
    if (!date) p.push("Choose the test date.");
    if (!acc.length) p.push("Choose at least one accommodation.");
    if (start === null) p.push("Choose a start time.");
    if (start === "" && !custom.trim()) p.push("Say what time would work.");
    setProblems(p);
    if (p.length) return;
    const it = items?.find((x) => String(x.id) === assess);
    setBusy(true);
    try {
      const r = await api<any>("/api/requests/bookings", { course_id: Number(course), assessment_id: it ? it.id : null, assessment_name: it ? it.name : other.trim(), date,
        start, second_start: split ? secondValue : "", custom_request: start === "" ? custom.trim() : "", accommodations: acc, note: note.trim() });
      toast(r.status === "needs_time" ? "Sent to your teacher, who will choose a time with you." : `Booked.${r.invited ? " Check your calendar for the invite." : ""}`);
      await queryClient.invalidateQueries({ queryKey: LISTS });
      nav("/requests/mine");
    } catch (err) { setProblems([(err as Error).message]); setBusy(false); }
  };
  return (
    <form onSubmit={submit} noValidate>
      <Sheet title="Book test accommodations" hint={`For an in-class summative. Book at least ${o.notice_hours} hours ahead; you'll test in your usual classroom.${me.calendar ? (me.student_invites ? " You and your teacher get a calendar invite." : " Your teacher gets a calendar invite.") : ""}`}>
        <div className="u-stack">
          <div className="u-form-grid">
            <Labelled label="Class">{(i) => <Select id={i} value={course} onChange={pickCourse} options={[["", "Choose a class"], ...me.student_courses.map((c) => [String(c.id), c.name] as [string, string])]} />}</Labelled>
            <Labelled label="Test">{(i) => <>
              <Select id={i} value={assess} disabled={!course || !items} onChange={(v) => { setAssess(v); const it = items?.find((x) => String(x.id) === v); if (it && !date) setDate(localDue(it.due_at, tz)); }}
                options={!course ? [["", "Choose a class first"]] : !items ? [["", "Loading…"]] : [["", items.length ? "Choose the test" : "No upcoming work found"],
                  ...items.map((it) => [String(it.id), `${it.kind === "S" ? "(S) " : ""}${it.name}, due ${day(localDue(it.due_at, tz))}`] as [string, string]), ["other", "Something else"]]} />
              {assess === "other" ? <TextInput value={other} onChange={setOther} placeholder="What's the test?" maxLength={255} aria-label="What's the test?" /> : null}
            </>}</Labelled>
            <Labelled label="Date">{(i) => <input id={i} type="date" className="u-input" min={todayIn(tz)} value={date} onChange={(e) => setDate(e.target.value)} />}</Labelled>
          </div>
          <fieldset className="rq-fieldset"><legend className="u-label">Accommodations</legend>
            {mineAcc.state === "tags" ? <p className="u-hint">Your accommodations on file. Untick any you don't need for this test.</p> : mineAcc.state === "unread" ? <p className="u-hint">Choose the accommodations you have. Your teacher will check them.</p> : null}
            <div className="u-chips">{accList.map((a) => <button key={a} type="button" className="u-chip" aria-pressed={acc.includes(a)} onClick={() => setAcc(acc.includes(a) ? acc.filter((x) => x !== a) : [...acc, a])}>{a}</button>)}</div>
            {acc.filter((a) => o.accommodation_notes[a]).length ? <ul className="u-small">{acc.filter((a) => o.accommodation_notes[a]).map((a) => <li key={a}>{o.accommodation_notes[a]}</li>)}</ul> : null}
          </fieldset>
          <fieldset className="rq-fieldset"><legend className="u-label">Start time</legend>
            <div className="rq-radios">{[...o.start_times.map((t) => ({ value: t.time, label: t.label })), { value: "", label: "None of these times work for me" }].map((s) => (
              <label key={s.value || "none"} className="u-check"><input type="radio" name="start" checked={start === s.value} onChange={() => setStart(s.value)} /> {s.label}</label>
            ))}</div>
            <p className="u-hint">Tests start and finish the same day.{o.test_time_note ? ` ${o.test_time_note}` : ""}</p>
          </fieldset>
          {split ? <Labelled label="Second sitting starts" hint={`Each sitting is ${best[0]} minutes, at least ${o.min_gap_minutes} minutes apart.`}>{(i) => (
            <Select id={i} value={secondValue} onChange={setSecond} options={later.length ? later.map((t) => [t.time, t.label] as [string, string]) : [["", "No later start time that day: choose a different first sitting"]]} />
          )}</Labelled> : null}
          {start === "" ? <Labelled label="What would work?">{(i) => <TextArea id={i} rows={2} maxLength={2000} value={custom} onChange={setCustom} placeholder="e.g. I have a doctor's appointment until 10. Your teacher will choose a time with you." />}</Labelled> : null}
          <Labelled label="Note for your teacher">{(i) => <TextArea id={i} rows={2} maxLength={2000} value={note} onChange={setNote} placeholder="Anything your teacher should know (optional)" />}</Labelled>
          <Problems list={problems} />
        </div>
      </Sheet>
      <div className="u-row end">
        <Link className="u-btn quiet" to="/requests/mine">Back</Link>
        <Button type="submit" variant="primary" busy={busy && "Booking…"}>{start === "" ? "Send to my teacher" : `Book${best.length > 1 ? " two sittings" : ` (${minutes} minutes)`}`}</Button>
      </div>
    </form>
  );
}

export function AbsenceForm() {
  const me = useMe();
  const o = me.options;
  const tz = o.timezone;
  const nav = useNavigate();
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [reasons, setReasons] = useState<string[]>([]);
  const [note, setNote] = useState("");
  const [work, setWork] = useState<{ courses: any[]; window_end: string } | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadErr, setLoadErr] = useState("");
  const [miss, setMiss] = useState<Record<number, boolean>>({});
  const [plans, setPlans] = useState<Record<string, { plan: string; by: string }>>({});
  const [extra, setExtra] = useState<Record<number, string>>({});
  const [problems, setProblems] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const seq = useRef(0);
  useUnsavedGuard(!!(start || note) && !busy);

  const load = async (s: string, e: string) => {
    if (!s || !e) return;
    const mine = ++seq.current;
    setLoading(true); setLoadErr("");
    try {
      const d = await api<{ courses: any[]; window_end: string }>(`/api/requests/absence-preview?start=${s}&end=${e}`);
      if (mine !== seq.current) return;
      setWork(d);
      setMiss(Object.fromEntries(d.courses.map((c) => [c.id, miss[c.id] ?? true])));
    } catch (err) { if (mine === seq.current) setLoadErr((err as Error).message); } finally { if (mine === seq.current) setLoading(false); }
  };
  const submit = async (ev: FormEvent) => {
    ev.preventDefault();
    const missing = (work?.courses || []).filter((c) => miss[c.id]);
    const p: string[] = [];
    if (!start || !end) p.push("Choose your dates.");
    if (!reasons.length) p.push("Choose a reason.");
    if (start && !missing.length) p.push("Choose at least one class you'll miss.");
    setProblems(p);
    if (p.length) return;
    const payload: Record<number, { plans: Record<string, { plan: string; by: string }>; extra: string }> = {};
    for (const c of missing) {
      const pl: Record<string, { plan: string; by: string }> = {};
      for (const it of c.items) { const x = plans[it.id]; if (x && (x.plan.trim() || x.by)) pl[it.id] = { plan: x.plan.trim(), by: x.by }; }
      payload[c.id] = { plans: pl, extra: (extra[c.id] || "").trim() };
    }
    setBusy(true);
    try {
      const r = await api<{ id: string }>("/api/requests/absences", { start, end, reasons, note: note.trim(), courses: payload });
      toast("Sent. Your teachers will see your plan in Canvas.");
      await queryClient.invalidateQueries({ queryKey: LISTS });
      nav(`/requests/mine?panel=absence:${r.id}`);
    } catch (err) { setProblems([(err as Error).message]); setBusy(false); }
  };
  return (
    <form onSubmit={submit} noValidate>
      <Sheet title="Plan an absence" hint="Plan at least a week ahead. Summative deadlines are usually set two or more weeks out; if you'll be away while a summative is in progress, plan with your teacher to work ahead.">
        <div className="u-stack">
          <div className="u-form-grid">
            <Labelled label="First day away">{(i) => <input id={i} type="date" className="u-input" min={todayIn(tz)} value={start}
              onChange={(e) => { const s = e.target.value; const en = !end || end < s ? s : end; setStart(s); setEnd(en); load(s, en); }} />}</Labelled>
            <Labelled label="Last day away">{(i) => <input id={i} type="date" className="u-input" min={start || todayIn(tz)} value={end} onChange={(e) => { setEnd(e.target.value); load(start, e.target.value); }} />}</Labelled>
          </div>
          <fieldset className="rq-fieldset"><legend className="u-label">Reason</legend>
            <div className="u-chips">{o.reasons.map((r) => <button key={r} type="button" className="u-chip" aria-pressed={reasons.includes(r)} onClick={() => setReasons(reasons.includes(r) ? reasons.filter((x) => x !== r) : [...reasons, r])}>{r}</button>)}</div>
          </fieldset>
          <Labelled label="Note for your teachers">{(i) => <TextArea id={i} rows={2} maxLength={2000} value={note} onChange={setNote} placeholder="Anything your teachers should know (optional)" />}</Labelled>
        </div>
      </Sheet>
      <Sheet title="Work while you're away" hint={work ? `Work due ${dates(start, work.window_end)}. Untick any class you won't miss. Each teacher approves their class's part of your plan.` : "Choose your dates to see the work due while you're out."}>
        {loading ? <p className="u-muted" role="status">Reading your classes from Canvas…</p> : loadErr ? <Notice tone="error">{loadErr}</Notice> : work ? (
          <div className="u-stack">
            {work.courses.map((c) => (
              <div key={c.id} className={"rq-course-card" + (miss[c.id] ? "" : " skipped")}>
                <label className="u-check rq-course-head"><input type="checkbox" checked={!!miss[c.id]} onChange={(e) => setMiss({ ...miss, [c.id]: e.target.checked })} />
                  <strong>{c.name}</strong><span className="u-fine">{c.teachers.map((t: any) => t.name).join(", ") || "no teacher listed"}</span></label>
                {miss[c.id] ? <>
                  {c.items.length ? <ul className="rq-items">{c.items.map((it: any) => {
                    const url = safeUrl(it.url);
                    return (
                      <li key={it.id}>
                        <div className="rq-item-head"><Kind kind={it.kind} />{url ? <a href={url} target="_blank" rel="noopener">{it.name}</a> : <span>{it.name}</span>}<span className="u-fine">due {when(it.due_at, tz)}</span></div>
                        <div className="rq-plan-row">
                          <TextInput value={plans[it.id]?.plan || ""} placeholder="Your plan, e.g. turn it in early, or ask for a new due date" aria-label={`Plan for ${it.name}`}
                            onChange={(v) => setPlans({ ...plans, [it.id]: { by: plans[it.id]?.by || "", plan: v } })} />
                          <label className="u-small u-row" style={{ gap: 4 }}>Done by <input type="date" className="u-input" style={{ width: 150 }} value={plans[it.id]?.by || ""}
                            onChange={(e) => setPlans({ ...plans, [it.id]: { plan: plans[it.id]?.plan || "", by: e.target.value } })} /></label>
                        </div>
                      </li>
                    );
                  })}</ul> : <p className="u-muted u-small">Nothing due in Canvas while you're out or in the {o.lookahead_days} days after.</p>}
                  <TextInput value={extra[c.id] || ""} onChange={(v) => setExtra({ ...extra, [c.id]: v })} placeholder="Anything else for this class, e.g. a lab or presentation to make up" aria-label={`Anything else for ${c.name}`} />
                </> : null}
              </div>
            ))}
          </div>
        ) : null}
      </Sheet>
      <Problems list={problems} />
      <div className="u-row end">
        <Link className="u-btn quiet" to="/requests/mine">Back</Link>
        <Button type="submit" variant="primary" busy={busy && "Sending…"}>Send to my teachers</Button>
      </div>
    </form>
  );
}

export function ChangeForm() {
  const nav = useNavigate();
  const [o, setO] = useState<any>(null);
  const [err, setErr] = useState("");
  const [drops, setDrops] = useState<number[]>([]);
  const [adds, setAdds] = useState<{ name: string; code: string }[]>([]);
  const [addIn, setAddIn] = useState("");
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [problems, setProblems] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  useUnsavedGuard(!!(reason || drops.length || adds.length) && !busy);
  useEffect(() => { api("/api/requests/changes/options").then(setO).catch((e) => setErr(e.message)); }, []);
  if (err) return <Notice tone="error">{err}</Notice>;
  if (!o) return <p className="u-muted" role="status">Loading…</p>;
  const addOne = () => {
    const name = addIn.trim();
    if (!name || adds.some((a) => a.name.toLowerCase() === name.toLowerCase()) || adds.length >= 6) return;
    const hit = o.catalog.find((c: any) => c.name.toLowerCase() === name.toLowerCase());
    setAdds([...adds, { name: hit ? hit.name : name, code: hit ? hit.code : "" }]);
    setAddIn("");
  };
  const who = ["the teachers of any class you'd drop", o.advisor ? `your advisor (${o.advisor})` : null].filter(Boolean).join(" and ");
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const extra = addIn.trim() ? [...adds, { name: addIn.trim(), code: "" }] : adds;
    const p: string[] = [];
    if (!drops.length && !extra.length) p.push("Choose a class to drop or a course to add.");
    if (!reason.trim()) p.push("Say why you'd like the change.");
    setProblems(p);
    if (p.length) return;
    setBusy(true);
    try {
      await api("/api/requests/changes", { drops, adds: extra, reason: reason.trim(), note: note.trim() });
      toast("Sent. You'll hear as each approval comes in.");
      await queryClient.invalidateQueries({ queryKey: LISTS });
      nav("/requests/mine");
    } catch (er) { setProblems([(er as Error).message]); setBusy(false); }
  };
  return (
    <form onSubmit={submit} noValidate>
      <Sheet title="Ask for a schedule change" hint={`Drop a class, add a course, or both. ${who.charAt(0).toUpperCase() + who.slice(1)} approve it; then the registrar makes the change in Blackbaud, and Canvas follows. Keep going to your current classes until it's done.`}>
        <div className="u-stack">
          <fieldset className="rq-fieldset"><legend className="u-label">Classes to drop</legend>
            {o.courses.length ? <div className="rq-radios">{o.courses.map((c: any) => (
              <label key={c.id} className="u-check"><input type="checkbox" checked={drops.includes(c.id)} onChange={(e) => setDrops(e.target.checked ? [...drops, c.id] : drops.filter((x) => x !== c.id))} /> {c.name}{c.teachers.length ? ` (${c.teachers.join(", ")})` : ""}</label>
            ))}</div> : <p className="u-muted">You're not in any classes in Canvas.</p>}
          </fieldset>
          <fieldset className="rq-fieldset"><legend className="u-label">Courses to add</legend>
            <p className="u-hint">{o.catalog.length ? "Choose from the school's course list, or type a course that isn't on it." : "Type the course's name."}</p>
            <div className="u-row">
              <input className="u-input" style={{ maxWidth: 360 }} list="rqCatalog" maxLength={120} placeholder="Start typing a course" aria-label="Course to add" value={addIn}
                onChange={(e) => setAddIn(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addOne(); } }} />
              <datalist id="rqCatalog">{o.catalog.map((c: any) => <option key={c.name} value={c.name} />)}</datalist>
              <Button onClick={addOne}>Add to the list</Button>
            </div>
            {adds.length ? <div className="u-chips">{adds.map((a) => <span key={a.name} className="u-chip">{a.name}<button type="button" className="u-x" aria-label={`Remove ${a.name}`} onClick={() => setAdds(adds.filter((x) => x !== a))}>×</button></span>)}</div> : null}
          </fieldset>
          <Labelled label="Why?">{(i) => <TextArea id={i} rows={3} maxLength={2000} value={reason} onChange={setReason} placeholder="e.g. Algebra 1 clashes with orchestra rehearsals" />}</Labelled>
          <Labelled label="Note for the registrar">{(i) => <TextArea id={i} rows={2} maxLength={2000} value={note} onChange={setNote} placeholder="Anything else the registrar should know (optional)" />}</Labelled>
          <Problems list={problems} />
        </div>
      </Sheet>
      <div className="u-row end">
        <Link className="u-btn quiet" to="/requests/mine">Back</Link>
        <Button type="submit" variant="primary" busy={busy && "Sending…"}>Send the request</Button>
      </div>
    </form>
  );
}
