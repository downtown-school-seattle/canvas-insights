// A planned absence and a schedule change, opened beside the list. What the
// person is asked to do comes first, then the whole record.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../lib/api";
import { Asked, FullHeading, State } from "../../ui/asked";
import { Button, Check, Notice, TextArea, TextInput, plural } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { PanelSection, SidePanel } from "../../ui/panel";
import { toast } from "../../ui/toast";
import { LISTS } from "./Requests";
import { CHANGE_CLASS, CHANGE_STATUS, COURSE_STATUS, CourseBadge, Kind, dates, day, offsetFor, safeUrl, useMe, when } from "./util";

function useRefresh(key: string) {
  const qc = useQueryClient();
  return async () => {
    await qc.invalidateQueries({ queryKey: [key] });
    await qc.invalidateQueries({ queryKey: LISTS });
    qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/requests/all") || x.queryKey[0] === "/api/home" });
  };
}

export function AbsencePanel({ id, onClose }: { id: string; onClose: () => void }) {
  const me = useMe();
  const key = `/api/requests/absences/${encodeURIComponent(id)}`;
  const q = useQuery<any>({ queryKey: [key], refetchInterval: 120_000 });
  const refresh = useRefresh(key);
  const confirm = useConfirm();
  if (q.isPending) return <SidePanel title="Loading…" onClose={onClose}><p className="u-muted">Loading the plan…</p></SidePanel>;
  if (q.error) return <SidePanel title="Planned absence" onClose={onClose}><Notice tone="error">{(q.error as Error).message}</Notice></SidePanel>;
  const a = q.data;
  const isStudent = a.relation === "student";
  const mine = !isStudent ? a.courses.filter((c: any) => c.can_decide) : [];
  const rest = a.courses.filter((c: any) => !mine.includes(c));
  const cancel = async () => {
    if (!(await confirm({ title: "Cancel this planned absence?", body: "Your teachers will be told.", yes: "Cancel the absence", no: "Keep it", danger: true }))) return;
    try { await api(`/api/requests/absences/${id}/cancel`, {}); toast("Cancelled. Your teachers have been told."); refresh(); } catch (e) { toast((e as Error).message, { kind: "error" }); }
  };
  const del = async () => {
    if (!(await confirm({ title: "Delete this planned absence for good?", body: "The student and teachers won't see it any more. This can't be undone.", yes: "Delete", danger: true }))) return;
    try { await api("/api/requests/delete", { absences: [id] }); toast("Deleted."); onClose(); refresh(); } catch (e) { toast((e as Error).message, { kind: "error" }); }
  };
  return (
    <SidePanel kicker={isStudent ? "Your planned absence" : "Planned absence"} title={isStudent ? dates(a.start, a.end) : a.student_name} onClose={onClose}
      foot={(isStudent && a.status === "active") || me.admin ? <>
        {isStudent && a.status === "active" ? <Button variant="quiet" onClick={cancel}>Cancel this absence</Button> : null}
        {me.admin ? <Button variant="danger" size="small" onClick={del}>Delete for good</Button> : null}
      </> : undefined}>
      <p className="rq-lede"><strong>{dates(a.start, a.end)}</strong>, {a.reasons.join(", ")}. Back {day(a.returns_on)}.</p>
      {a.note ? <blockquote className="note-in-margin"><p>{a.note}</p><cite>{isStudent ? "Your note" : a.student_name}</cite></blockquote> : null}
      {a.status === "cancelled" ? <Notice tone="error">This absence was cancelled.</Notice> : null}
      {mine.length ? (
        <Asked lede={`Look over the plan for your ${mine.length > 1 ? "classes" : "class"} and approve it or ask for changes. The rest of the plan is below.`}
          items={mine.map((c: any) => ({ key: String(c.course_id), node: <AbsenceCourse a={a} c={c} refresh={refresh} />, done: c.status !== "pending" }))} />
      ) : null}
      {mine.length && rest.length ? <FullHeading hint="Their other classes, to read.">The rest of the plan</FullHeading> : null}
      <div className="rq-courses-list">{rest.map((c: any) => <AbsenceCourse key={c.course_id} a={a} c={c} refresh={refresh} />)}</div>
    </SidePanel>
  );
}

export function CanvasChanges({ ch, docId, courseId, canReview, after, kind = "absence" }: { ch: any; docId: string; courseId: number; canReview: boolean; after: () => void; kind?: string }) {
  const [busy, setBusy] = useState(false);
  if (!ch) return null;
  const d = (x: string) => new Date(x).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  const lines = [...(ch.new || []).map((x: any) => `New: ${x.name}${x.due_at ? ` (due ${d(x.due_at)})` : ""}`),
    ...(ch.moved || []).map((x: any) => `Due date moved: ${x.name}${x.now ? ` (now ${d(x.now)})` : " (no due date now)"}`),
    ...(ch.gone || []).map((x: any) => `No longer in Canvas for these dates: ${x.name}`)];
  return (
    <Notice tone="warn">
      <div>
        <strong>Canvas changed since this was set.</strong>
        <ul>{lines.map((t, i) => <li key={i}>{t}</li>)}</ul>
        <p className="u-small">{canReview ? "Update your part if it should change, or mark it reviewed if it's fine as it is." : "This class's teachers have been told."}</p>
        {canReview ? <Button size="small" busy={busy} onClick={async () => {
          setBusy(true);
          try { await api("/api/watch/reviewed", { kind, id: docId, course_id: courseId }); after(); } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
        }}>Mark as reviewed</Button> : null}
      </div>
    </Notice>
  );
}

function AbsenceCourse({ a, c, refresh }: { a: any; c: any; refresh: () => void }) {
  const me = useMe();
  const tz = me.options.timezone;
  const isStudent = a.relation === "student";
  const editable = isStudent && a.status === "active";
  const deciding = c.can_decide && a.status === "active";
  const [plans, setPlans] = useState<Record<string, { plan: string; by: string }>>(() =>
    Object.fromEntries(c.items.map((it: any) => [it.id, { plan: it.plan?.plan || "", by: it.plan?.by || "" }])));
  const [extra, setExtra] = useState("");
  const [note, setNote] = useState("");
  const [apply, setApply] = useState(true);
  const [add, setAdd] = useState("");
  const [due, setDue] = useState<Record<string, { date: string; time: string }>>({});
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const run = async (label: string, fn: () => Promise<void>) => {
    setBusy(label); setErr("");
    try { await fn(); } catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };
  const savePlan = () => run("save", async () => {
    const out: Record<string, { plan: string; by: string }> = {};
    for (const [aid, p] of Object.entries(plans)) if (p.plan.trim() || p.by) out[aid] = { plan: p.plan.trim(), by: p.by };
    await api(`/api/requests/absences/${a.id}/courses/${c.course_id}/plan`, { plans: out, extra: extra.trim() });
    toast("Saved. Your teacher has been told.");
    setExtra("");
    refresh();
  });
  const decide = (decision: "approve" | "changes") => run(decision, async () => {
    const new_due: Record<string, string> = {};
    for (const [aid, v] of Object.entries(due)) if (v.date) { const local = `${v.date}T${v.time || c.due_time || "23:59"}`; new_due[aid] = local + ":00" + offsetFor(local, tz); }
    const r = await api<any>(`/api/requests/absences/${a.id}/courses/${c.course_id}/decision`, { decision, note: note.trim(), new_due, apply_in_canvas: apply });
    const failed = Object.values(r.new_due || {}).filter((n: any) => n.error).length;
    toast(`${decision === "approve" ? "Approved." : "Sent back to the student."}${failed ? ` ${plural(failed, "due date")} couldn't be set in Canvas.` : ""} The student has been told.`);
    setNote("");
    refresh();
  });
  const addItem = () => run("add", async () => {
    await api(`/api/requests/absences/${a.id}/courses/${c.course_id}/items`, { text: add.trim() });
    setAdd("");
    refresh();
  });
  const canEditPlan = editable && (c.status !== "approved" || c.items.some((it: any) => it.new));

  return (
    <section className={"rq-course-card" + (c.status === "approved" ? " approved" : c.status === "changes" ? " flagged" : "")}>
      <div className="rq-course-head"><strong>{c.name}</strong><span className="u-fine">{c.teacher_names.join(", ")}</span><CourseBadge c={c} /></div>
      {c.decided_by ? <p className="u-fine">{COURSE_STATUS[c.status]} by {c.decided_by}{c.decided_at ? `, ${when(c.decided_at, tz)}` : ""}</p> : null}
      <CanvasChanges ch={c.canvas_changes} docId={a.id} courseId={c.course_id} canReview={c.can_decide} after={refresh} />
      {c.teacher_note ? <blockquote className="note-in-margin"><p>{c.teacher_note}</p><cite>{c.decided_by}</cite></blockquote> : null}
      {c.items_note ? <Notice tone="error">{c.items_note}</Notice> : null}
      {c.items.length || c.extra.length || c.other_plans?.length ? (
        <ul className="rq-items">
          {c.items.map((it: any) => {
            const url = safeUrl(it.url);
            return (
              <li key={it.id} className={it.new ? "new" : undefined}>
                <div className="rq-item-head"><Kind kind={it.kind} />{url ? <a href={url} target="_blank" rel="noopener">{it.name}</a> : <span>{it.name}</span>}
                  <span className="u-fine">due {when(it.due_at, tz)}</span>{it.new ? <span className="u-tag mark">New since planned</span> : null}</div>
                {canEditPlan ? (
                  <div className="rq-plan-row">
                    <TextInput value={plans[it.id]?.plan || ""} placeholder="Your plan, e.g. turn it in early, or ask for a new due date" aria-label={`Plan for ${it.name}`}
                      onChange={(v) => setPlans({ ...plans, [it.id]: { ...plans[it.id], plan: v } })} />
                    <label className="u-small u-row" style={{ gap: 4 }}>Done by <input type="date" className="u-input" style={{ width: 150 }} value={plans[it.id]?.by || ""}
                      onChange={(e) => setPlans({ ...plans, [it.id]: { ...plans[it.id], by: e.target.value } })} /></label>
                  </div>
                ) : it.plan ? <p className="u-small"><strong>Plan: </strong>{it.plan.plan}{it.plan.by ? ` (done by ${day(it.plan.by)})` : ""}</p>
                  : <p className="u-small u-muted">No plan written for this yet.</p>}
                {it.new_due ? <p className={"u-small" + (it.new_due.error ? " u-error" : "")}>{it.new_due.error ? `New due date not set in Canvas: ${it.new_due.error}` : `New due date ${when(it.new_due.due_at, tz)}${it.new_due.applied ? ", set in Canvas" : ""}`}</p> : null}
                {deciding ? (
                  <label className="u-small u-row" style={{ gap: 6 }}>New due date for this student
                    <input type="date" className="u-input" style={{ width: 150 }} aria-label={`New due date for ${it.name}`} value={due[it.id]?.date || ""} onChange={(e) => setDue({ ...due, [it.id]: { time: due[it.id]?.time || c.due_time || "23:59", date: e.target.value } })} />
                    at <input type="time" className="u-input" style={{ width: 110 }} aria-label={`Due time for ${it.name}`} value={due[it.id]?.time || c.due_time || "23:59"} onChange={(e) => setDue({ ...due, [it.id]: { date: due[it.id]?.date || "", time: e.target.value } })} />
                  </label>
                ) : null}
              </li>
            );
          })}
          {c.extra.map((x: any, i: number) => <li key={"x" + i} className="extra"><span>{x.text}</span> <span className="u-fine">{x.by === "teacher" ? x.by_name : "student"}</span></li>)}
          {(c.other_plans || []).map((p: any, i: number) => <li key={"o" + i} className="extra u-muted">Plan for an assignment no longer due in this window: {p.plan}</li>)}
        </ul>
      ) : <p className="u-muted u-small">Nothing due in Canvas while the student is out.</p>}
      {canEditPlan ? (
        <div className="u-stack rq-actions">
          <TextInput value={extra} onChange={setExtra} placeholder="Add something else for this class (optional)" aria-label="Something else for this class" />
          <div><Button busy={busy === "save" && "Saving…"} onClick={savePlan}>Save my plan</Button></div>
        </div>
      ) : null}
      {deciding ? (
        <div className="u-stack rq-actions">
          <div className="u-row"><TextInput className="u-grow" value={add} onChange={setAdd} placeholder="Add to the list, e.g. make up the lab Tuesday" aria-label="Add to the list" />
            <Button variant="quiet" busy={busy === "add"} disabled={!add.trim()} onClick={addItem}>Add</Button></div>
          <TextArea rows={2} value={note} onChange={setNote} keep={`rq-decide:${location.search}`} placeholder="Note to the student (required if asking for changes)" aria-label="Note to the student" />
          <Check checked={apply} onChange={setApply}>Set new due dates in Canvas for this student</Check>
          <div className="u-row end">
            <Button busy={busy === "changes" && "Saving…"} onClick={() => decide("changes")}>Ask for changes</Button>
            <Button variant="primary" busy={busy === "approve" && "Saving…"} onClick={() => decide("approve")}>{c.status === "approved" ? "Approve again" : "Approve"}</Button>
          </div>
        </div>
      ) : null}
      {err ? <Notice tone="error">{err}</Notice> : null}
    </section>
  );
}

export function ChangePanel({ id, onClose }: { id: string; onClose: () => void }) {
  const me = useMe();
  const tz = me.options.timezone;
  const key = `/api/requests/changes/${encodeURIComponent(id)}`;
  const q = useQuery<any>({ queryKey: [key] });
  const qc = useQueryClient();
  const refresh = useRefresh(key);
  const confirm = useConfirm();
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [regNote, setRegNote] = useState("");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  if (q.isPending) return <SidePanel title="Loading…" onClose={onClose}><p className="u-muted">Loading…</p></SidePanel>;
  if (q.error) return <SidePanel title="Schedule change" onClose={onClose}><Notice tone="error">{(q.error as Error).message}</Notice></SidePanel>;
  const d = q.data;
  const rel = new Set<string>(d.relation);
  const open = d.status === "waiting" || d.status === "ready";
  const act = async (label: string, path: string, body: unknown) => {
    setBusy(label); setErr("");
    try { qc.setQueryData([key], await api(key + path, body)); toast("Saved."); refresh(); } catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };
  const summary = <p className="u-small">{d.drops.length ? `Drop ${d.drops.map((x: any) => x.name).join(", ")}` : ""}{d.drops.length && d.adds.length ? "; add " : d.adds.length ? "Add " : ""}{d.adds.map((x: any) => x.name).join(", ")}. Why: {d.reason}</p>;
  const asked: any[] = [];
  const parts = Object.entries<any>(d.approvals);
  for (const [k, p] of parts) {
    if (!rel.has("part:" + k)) continue;
    const mineToGive = p.status === "waiting" && d.status === "waiting";
    asked.push({ key: k, title: `Approve or decline${k === "advisor" ? ", as advisor" : `: ${p.label}`}`, done: !mineToGive,
      sub: mineToGive ? "" : p.status === "waiting" ? "no longer needed" : `${p.status === "approved" ? "you approved" : "you declined"}${p.at ? ` ${when(p.at, tz)}` : ""}`,
      body: mineToGive ? <div className="u-stack">{summary}
        <TextArea rows={2} value={notes[k] || ""} onChange={(v) => setNotes({ ...notes, [k]: v })} placeholder="A note for the student (needed to decline)" aria-label="Note" />
        <div className="u-row end"><Button busy={busy === k + "n"} onClick={() => act(k + "n", "/decision", { part: k, decision: "decline", note: (notes[k] || "").trim() })}>Decline</Button>
          <Button variant="primary" busy={busy === k + "y"} onClick={() => act(k + "y", "/decision", { part: k, decision: "approve", note: (notes[k] || "").trim() })}>Approve</Button></div></div> : null });
  }
  if (rel.has("registrar") && open) {
    asked.push({ key: "reg", title: d.status === "ready" ? "Make it in Blackbaud" : "Make it in Blackbaud, once every approval is in", sub: d.status === "ready" ? "every approval is in" : "still waiting for approvals",
      body: <div className="u-stack">{summary}
        <TextArea rows={2} value={regNote} onChange={setRegNote} placeholder="e.g. Moved to Ceramics, block 4 (needed to decline)" aria-label="Note for the student" />
        <div className="u-row end"><Button busy={busy === "decline"} onClick={() => act("decline", "/finish", { outcome: "declined", note: regNote.trim() })}>Decline</Button>
          <Button variant="primary" busy={busy === "done"} onClick={async () => {
            if (d.status !== "ready" && !(await confirm({ title: "Mark it done anyway?", body: "Not every approval is in. Mark it done anyway (it was settled another way)?", yes: "Mark done" }))) return;
            act("done", "/finish", { outcome: "done", note: regNote.trim(), anyway: d.status !== "ready" });
          }}>{d.status === "ready" ? "Mark done in Blackbaud" : "Mark done anyway"}</Button></div></div> });
  }
  return (
    <SidePanel kicker="Schedule change" title={rel.has("student") ? "Your schedule change" : d.student_name} onClose={onClose}
      foot={rel.has("student") && open ? <Button variant="quiet" busy={busy === "cancel"} onClick={async () => {
        if (await confirm({ title: "Cancel your schedule change request?", yes: "Cancel the request", no: "Keep it", danger: true })) act("cancel", "/cancel", {});
      }}>Cancel this request</Button> : undefined}>
      {asked.length ? <Asked lede="What this request needs from you. The whole request is below." items={asked} /> : null}
      {err ? <Notice tone="error">{err}</Notice> : null}
      {asked.length ? <FullHeading>The whole request</FullHeading> : null}
      <PanelSection>
        <p><State kind={CHANGE_CLASS[d.status]}>{CHANGE_STATUS[d.status] || d.status}</State></p>
        <dl className="u-dl">
          {d.drops.length ? <><dt>Drop</dt><dd>{d.drops.map((x: any) => x.name + (x.teacher_names.length ? ` (${x.teacher_names.join(", ")})` : "")).join(", ")}</dd></> : null}
          {d.adds.length ? <><dt>Add</dt><dd>{d.adds.map((x: any) => x.name + (x.code ? ` (${x.code})` : "")).join(", ")}</dd></> : null}
          <dt>Why</dt><dd>{d.reason}</dd>
          {d.note ? <><dt>Note</dt><dd>{d.note}</dd></> : null}
          <dt>Asked</dt><dd>{when(d.created_at, tz)}</dd>
        </dl>
      </PanelSection>
      <PanelSection title="Approvals">
        {parts.length ? (
          <ul className="rq-parts">{parts.map(([k, p]) => (
            <li key={k}><span><strong>{k === "advisor" ? "Advisor" : p.label}</strong> <span className="u-fine">{p.names}</span></span>
              <State kind={p.status === "waiting" ? "pending" : p.status === "approved" ? "approved" : "changes"}>{p.status === "waiting" ? "Waiting" : p.status === "approved" ? "Approved" : "Declined"}</State>
              {p.by ? <span className="u-fine" style={{ flexBasis: "100%" }}>{p.by}, {when(p.at, tz)}{p.note ? `: ${p.note}` : ""}</span> : null}</li>
          ))}</ul>
        ) : <p className="u-muted u-small">No approvals needed: it went straight to the registrar.</p>}
      </PanelSection>
      {d.done_by ? <Notice tone={d.status === "done" ? "ok" : undefined}>{d.status === "done" ? "Made in Blackbaud by " : "Declined by "}{d.done_by}, {when(d.done_at, tz)}{d.registrar_note ? `: ${d.registrar_note}` : ""}</Notice> : null}
    </SidePanel>
  );
}
