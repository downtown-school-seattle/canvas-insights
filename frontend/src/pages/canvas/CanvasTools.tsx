// Canvas tools: a one-button Canvas check-up, and earlier courses for
// teachers. As the classic page (canvas_tools.js).

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { api } from "../../lib/api";
import { boot, appName } from "../../lib/boot";
import { remember } from "../../shell/Find";
import { Button, Field, Loading, Notice, PageHead, Select, Sheet, TextInput, plural, Help } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { PersonSearch } from "../../ui/pick";
import { toast } from "../../ui/toast";
import "./canvas.css";
import { undone } from "../../lib/surprise";

const when = (iso?: string) => (iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "");
const day = (iso?: string) => (iso ? new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : "");
const extra = () => (boot() as any).canvas_tools || {};
// A course in Canvas itself. Canvas's address comes with every page (a page opened from the menu, not
// loaded fresh, has no extras of its own); without it the name isn't a link, never one to Insights.
const CanvasLink = ({ id, children }: { id: number | string; children: React.ReactNode }) => {
  const canvas = boot().canvas_url || extra().canvas_url;
  return canvas ? <a href={`${canvas}/courses/${id}`} target="_blank" rel="noopener">{children}</a> : <>{children}</>;
};

export default function CanvasTools() {
  const { tab } = useParams();
  const cur = tab === "access" ? "access" : "checkup";
  const loc = useLocation();
  const nav = useNavigate();
  useEffect(() => { document.title = `Canvas tools · ${appName()}`; remember("Canvas tools"); }, []);
  // Links from before: /canvas#access.
  useEffect(() => { const h = loc.hash.slice(1); if (h === "access" || h === "checkup") nav(`/canvas/${h}`, { replace: true }); }, [loc.hash, nav]);
  return (
    <div className="ct-page">
      <PageHead title="Canvas tools" />
      <nav className="u-tabs" aria-label="Canvas tools">
        <Link to="/canvas/checkup" aria-current={cur === "checkup" ? "page" : undefined}>Check-up</Link>
        <Link to="/canvas/access" aria-current={cur === "access" ? "page" : undefined}>Earlier courses for teachers</Link>
      </nav>
      <div className="ct-body">{cur === "access" ? <Access /> : <Checkup />}</div>
      <p className="u-fine ct-foot">Changes are made in Canvas as you, with your Canvas sign-in (they need a Canvas admin role), only after you've ticked them, and can be undone here. Deleted courses can also be restored by a Canvas admin.</p>
    </div>
  );
}

// --- Check-up ---------------------------------------------------------------------

function Checkup() {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const q = useQuery<any>({ queryKey: ["/api/canvas/checkup"] });
  const [running, setRunning] = useState(false);
  const [fixing, setFixing] = useState(false);
  const [picked, setPicked] = useState<Set<string> | null>(null);
  const pickedFor = useRef("");
  if (q.isPending) return <Loading />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const { run, groups } = q.data;
  const set = (next: any) => qc.setQueryData(["/api/canvas/checkup"], { ...q.data, ...next });
  const applied = run?.applied || {};
  let chosen = picked;
  if (run && (pickedFor.current !== run.id || !chosen)) {
    chosen = new Set(run.rows.filter((r: any) => r.fix && r.default && !applied[r.id]?.ok).map((r: any) => r.id));
  }
  chosen = new Set([...(chosen || [])].filter((id) => !applied[id]?.ok));
  const choose = (s: Set<string>) => { pickedFor.current = run.id; setPicked(s); };
  const kinds = run ? Object.keys(groups).filter((k) => run.rows.some((r: any) => r.kind === k)) : [];
  const anyDone = Object.values<any>(applied).some((a) => a.ok && !a.undone);
  return (
    <div className="u-stack">
      <p className="u-lede"><Help text={`One look over your whole Canvas account for what usually needs tidying. Each finding says why it matters; tick the fixes you want and Insights makes them, as you. Anything here can be undone.`} /></p>
      <div className="u-row">
        <Button variant="primary" busy={running && "Reading every course in Canvas…"} onClick={async () => {
          setRunning(true);
          try { const out = await api<any>("/api/canvas/checkup", {}); pickedFor.current = ""; setPicked(null); set({ run: out, groups: out.groups }); }
          catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setRunning(false); }
        }}>{run ? "Run the check-up again" : "Run the check-up"}</Button>
        {running ? <span className="u-muted u-small">A minute or two for a big account.</span> : run ? <span className="u-muted u-small">Last run {when(run.at)} by {run.by}</span> : null}
      </div>
      {extra().blackbaud ? <p className="u-fine">Closing courses at the end of a term, and getting next term's ready, is on <a href="/blackbaud#term">Blackbaud, End of term</a>.</p> : null}
      {run && !kinds.length ? <Sheet title="All tidy" hint={`Nothing to fix across ${plural(run.courses, "course")}.`}>{null}</Sheet> : null}
      {run ? kinds.map((k) => {
        const rows = run.rows.filter((r: any) => r.kind === k);
        const [title, why] = groups[k];
        const fixable = rows.filter((r: any) => r.fix && !applied[r.id]?.ok);
        return (
          <Sheet key={k} title={`${title} (${rows.length})`} hint={why}>
            <ul className="plain checkup-list">{rows.map((r: any) => {
              const a = applied[r.id];
              const meta = [r.code, r.term, r.students ? plural(r.students, "student") : "", r.teachers.join(", ")].filter(Boolean).join(", ");
              return (
                <li key={r.id} className={a ? (a.ok ? (a.undone ? "undone" : "done") : "bad") : ""}>
                  {r.fix && !a?.ok ? <label className="check"><input type="checkbox" checked={chosen!.has(r.id)} onChange={(e) => { const s = new Set(chosen); e.target.checked ? s.add(r.id) : s.delete(r.id); choose(s); }} /> <span>{r.label}</span></label>
                    : <span className="row-text">{r.label}</span>}
                  <span className="u-muted"> {meta}{meta ? ". " : " "}</span>
                  <CanvasLink id={r.course_id}>Open in Canvas</CanvasLink>
                  {a ? <span className={a.ok ? "ok-tag" : "bad-tag"}>{a.ok ? (a.undone ? " Undone" : " Done") : ` Didn't work: ${a.message || ""}`}</span> : null}
                </li>
              );
            })}</ul>
            {fixable.length ? <Button variant="quiet" size="small" onClick={() => choose(new Set([...chosen!, ...fixable.map((r: any) => r.id)]))}>Tick all {fixable.length}</Button> : null}
          </Sheet>
        );
      }) : null}
      {run?.rows.some((r: any) => r.fix) ? <div className="ct-save">
        <Button variant="primary" disabled={!chosen!.size} busy={fixing && "Making changes…"} onClick={async () => {
          const rows = run.rows.filter((r: any) => chosen!.has(r.id));
          if (!(await confirm({ title: `Make ${plural(rows.length, "change")} in Canvas, as you?`, body: <ul className="ct-confirm">{rows.map((r: any) => <li key={r.id}>{r.label}</li>)}</ul>, yes: `Make ${plural(rows.length, "fix", "fixes")}`, no: "Not now" }))) return;
          setFixing(true);
          try {
            let left = 1, out: any = null;
            while (left) { out = await api<any>(`/api/canvas/checkup/${run.id}/apply`, { ids: [...chosen!] }); left = out.left; }
            set({ run: { ...run, applied: out.applied } });
            const bad = Object.entries<any>(out.applied).filter(([id, a]) => chosen!.has(id) && !a.ok).length;
            toast(bad ? `${plural(bad, "fix", "fixes")} didn't work; see the list.` : "Done in Canvas.", { kind: bad ? "error" : undefined });
          } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setFixing(false); }
        }}>{chosen!.size ? `Make ${plural(chosen!.size, "fix", "fixes")}` : "Tick the fixes to make"}</Button>
        {anyDone ? <Button variant="quiet" onClick={async () => {
          if (!(await confirm({ title: "Undo every fix made from this check-up?", body: "Insights puts each course back as it was, as you.", yes: "Undo them", no: "Keep them" }))) return;
          try { const out = await api<any>(`/api/canvas/checkup/${run.id}/undo`, {}); set({ run: { ...run, applied: out.applied } }); toast(undone("Undone in Canvas.")); }
          catch (e) { toast((e as Error).message, { kind: "error" }); }
        }}>Undo this check-up's fixes</Button> : null}
      </div> : null}
      {run ? <p className="u-fine">{plural(run.courses, "course")} looked at{run.terms.length ? `; current term: ${run.terms.join(", ")}` : ""}.</p> : null}
    </div>
  );
}

// --- Earlier courses for teachers ---------------------------------------------------------

function Access() {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const q = useQuery<any>({ queryKey: ["/api/canvas/access"] });
  const [teacher, setTeacher] = useState<{ id: any; name: string; preset?: any[] } | null>(null);
  const pickRef = useRef<HTMLDivElement>(null);
  if (q.isPending) return <Loading />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const base = q.data;
  const reload = () => qc.invalidateQueries({ queryKey: ["/api/canvas/access"] });
  const active = base.grants.filter((g: any) => g.status === "active");
  return (
    <div className="u-stack">
      <p className="u-lede"><Help text={`A teacher new to the school, or new to a course, can look at and copy from earlier years' Canvas courses for it, even after those courses have ended. Find the teacher; Insights suggests earlier courses with the same codes as what they teach now.`} /></p>
      {base.requests.length ? <Sheet title={`Asked for (${base.requests.length})`} hint="Teachers asked from Scope & sequence.">
        <ul className="plain checkup-list">{base.requests.map((a: any) => <li key={a.id}>
          <strong>{a.teacher_name}</strong><span className="u-muted"> {a.names.length ? a.names.join(", ") : plural(a.courses.length, "course")}{a.note ? `, “${a.note}”` : ""} </span>
          <Button size="small" onClick={() => { setTeacher({ id: a.teacher_id, name: a.teacher_name, preset: a.courses }); setTimeout(() => pickRef.current?.scrollIntoView({ block: "start" }), 50); }}>Review and give access</Button>{" "}
          <Button size="small" variant="quiet" onClick={async () => {
            try { await api(`/api/canvas/access/requests/${a.id}/decline`, {}); await reload(); toast(`Declined ${a.teacher_name}'s request.`); } catch (e) { toast((e as Error).message, { kind: "error" }); }
          }}>Decline</Button>
        </li>)}</ul>
      </Sheet> : null}
      <Sheet title="Give a teacher access">
        <div className="ct-find"><PersonSearch endpoint="/api/people" listKey="people" label="Teacher" placeholder="Type a teacher's name" value={teacher ? { id: teacher.id, name: teacher.name } : null}
          onChange={(p) => setTeacher(p ? { id: p.id, name: p.name } : null)} /></div>
      </Sheet>
      <div ref={pickRef}>{teacher ? <Suggest key={`${teacher.id}:${(teacher.preset || []).join(",")}`} base={base} teacher={teacher} done={() => { setTeacher(null); reload(); }} /> : null}</div>
      <Sheet title={`Access given (${active.length} current)`} hint="Each is a section of its own in the earlier course, so it ends on its date without touching anyone else's access.">
        {active.length ? <ul className="plain checkup-list">{active.map((g: any) => <li key={g.id}>
          <strong>{g.teacher_name}</strong>, <CanvasLink id={g.course_id}>{g.course_name || `Course ${g.course_id}`}</CanvasLink>
          <span className="u-muted"> {(base.roles[g.role] || g.role).split(" (")[0]} until {day(g.until)}, given by {g.granted_by} </span>
          <Button size="small" variant="quiet" onClick={async () => {
            if (!(await confirm({ title: `Remove ${g.teacher_name}'s access to ${g.course_name}?`, body: "Their section in that course is removed now, instead of on its date.", yes: "Remove access", no: "Keep it", danger: true }))) return;
            try { await api(`/api/canvas/access/${g.id}/remove`, {}); await reload(); toast("Access removed."); } catch (e) { toast((e as Error).message, { kind: "error" }); }
          }}>Remove now</Button>
        </li>)}</ul> : <p className="u-muted">None yet.</p>}
      </Sheet>
    </div>
  );
}

function Suggest({ base, teacher, done }: { base: any; teacher: { id: any; name: string; preset?: any[] }; done: () => void }) {
  const q = useQuery<any>({ queryKey: [`/api/canvas/access/suggest/${teacher.id}?name=${encodeURIComponent(teacher.name || "")}`] });
  const [picked, setPicked] = useState<Set<any>>(new Set(teacher.preset || []));
  const [role, setRole] = useState<string>(Object.keys(base.roles)[0]);
  const [until, setUntil] = useState<string>(base.default_until);
  const [busy, setBusy] = useState(false);
  if (q.isPending) return <Sheet title={`Earlier courses for ${teacher.name}`}><Loading label="Finding the courses they teach, and earlier courses with the same codes…" /></Sheet>;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const s = q.data;
  const byYear: Record<string, any[]> = {};
  s.courses.forEach((c: any) => { (byYear[c.year || "Undated"] = byYear[c.year || "Undated"] || []).push(c); });
  return (
    <Sheet title={`Earlier courses for ${s.teacher.name}`} hint={s.teaching.length ? `They teach ${s.teaching.map((c: any) => c.code || c.name).join(", ")} now. These are earlier Canvas courses with the same codes.` : "They aren't teaching any courses in Canvas yet, so there's nothing to match. Add them to this year's courses first."}>
      {s.courses.length ? <>
        {Object.entries(byYear).map(([y, cs]) => <fieldset key={y} className="ct-year"><legend>{y}</legend>
          {cs.map((c: any) => <label key={c.id} className="check block"><input type="checkbox" checked={picked.has(c.id) || c.granted} disabled={c.granted} onChange={(e) => { const n = new Set(picked); e.target.checked ? n.add(c.id) : n.delete(c.id); setPicked(n); }} />
            {" "}{c.name} <span className="u-muted">{[c.code, c.term, c.teachers.join(", ")].filter(Boolean).join(", ")}{c.granted ? ", already has access" : ""}</span></label>)}
        </fieldset>)}
        <div className="u-grid2">
          <Field label="As" htmlFor="accRole"><Select id="accRole" value={role} onChange={setRole} options={Object.entries<string>(base.roles)} /></Field>
          <Field label="Until" htmlFor="accUntil" hint="After this date the course is read-only for them; they can still copy from it."><TextInput id="accUntil" type="date" value={until} onChange={setUntil} /></Field>
        </div>
        <div className="u-row"><Button variant="primary" disabled={!picked.size} busy={busy && "Giving access in Canvas…"} onClick={async () => {
          setBusy(true);
          try {
            const out = await api<any>("/api/canvas/access", { teacher_id: teacher.id, courses: [...picked], role, until });
            const bad = out.results.filter((r: any) => !r.ok);
            const reopened = out.results.filter((r: any) => r.ok && r.method === "reopened");
            toast(`${s.teacher.name} has access to ${plural(out.results.length - bad.length, "course")}.${reopened.length ? ` For ${plural(reopened.length, "ended course")}, Insights opened it for a moment to add them, then put its dates back.` : ""}`);
            if (bad.length) toast(`Canvas didn't allow ${plural(bad.length, "course")}: ${bad[0].message}`, { kind: "error" });
            done();
          } catch (e) { toast((e as Error).message, { kind: "error" }); setBusy(false); }
        }}>Give access</Button></div>
      </> : <p className="u-muted">No earlier courses with those codes.</p>}
    </Sheet>
  );
}
