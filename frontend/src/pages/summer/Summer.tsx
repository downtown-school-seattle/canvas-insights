// New school year: August's work in order (insights/summer.py). Each step says where it stands from what Insights
// keeps; its buttons use the same endpoints as the step's own page, after a preview and a yes.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useEffect, useState } from "react";
import { api } from "../../lib/api";
import { appName } from "../../lib/boot";
import { remember } from "../../shell/Find";
import { AppLink } from "../../shell/Shell";
import { Button, ButtonLink, Loading, Notice, PageHead, Progress, Sheet, Tag, plural } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { Segmented } from "../../ui/pick";
import { toast } from "../../ui/toast";
import "./summer.css";

type Step = { key: string; title: string; state: "done" | "ready" | "waiting"; detail: string; href: string; depends: string[];
  waiting_for?: string[]; [k: string]: any };
type View = { year: string; years: string[]; steps: Step[]; done: number; of: number };

const KINDS: Record<string, string> = { account: "Canvas accounts", link: "sections to link", course: "new courses", section: "new sections",
  blueprint: "blueprint links", copy: "courses to copy into", rename_course: "course names", rename_section: "section names", teacher: "teachers",
  enroll: "students to add", reactivate: "enrollments to switch back on", drop: "enrollments to make inactive", sync: "dates" };
const err = (e: unknown) => toast((e as Error).message, { kind: "error" });

export default function Summer() {
  const [year, setYear] = useState("");
  const q = useQuery<View>({ queryKey: [`/api/summer${year ? `?year=${year}` : ""}`] });
  useEffect(() => { document.title = `New school year · ${appName()}`; remember("New school year"); }, []);
  if (q.isPending) return <><PageHead kicker="Admin" title="New school year" /><Loading /></>;
  if (q.error) return <><PageHead kicker="Admin" title="New school year" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  const titles = Object.fromEntries(d.steps.map((s) => [s.key, s.title]));
  return (
    <div className="sm-page">
      <PageHead kicker="Admin" title="New school year" actions={<Segmented label="School year" value={d.year} onChange={setYear} options={d.years.map((y) => [y, y] as [string, string])} />} />
      <Sheet hint="August's work in the order it depends on. Each step shows where it stands; nothing changes until you say yes to it, and each step's own page has the details.">
        <Progress value={d.done} max={d.of} label={`${d.done} of ${d.of} steps done`} />
        <ol className="sm-steps">
          {d.steps.map((s, i) => <li key={s.key} className={`sm-step is-${s.state}`}>
            <span className="sm-mark" aria-hidden="true">{s.state === "done" ? "✓" : i + 1}</span>
            <div className="sm-body">
              <h2 className="sm-title">{s.title} {s.state === "done" ? <Tag tone="green">Done</Tag> : s.state === "ready" ? <Tag tone="mark">Ready</Tag> : <Tag>Waiting</Tag>}</h2>
              <p className="u-small">{s.detail}</p>
              {s.state === "waiting" && s.waiting_for?.length ? <p className="u-small u-muted">After: {s.waiting_for.map((k) => titles[k] || k).join(", ")}.</p> : null}
              <Actions s={s} year={d.year} />
            </div>
          </li>)}
        </ol>
      </Sheet>
    </div>
  );
}

function useRefresh() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/summer") });
}

function Actions({ s, year }: { s: Step; year: string }) {
  const open = <AppLink href={s.href} className="u-small">Open its page</AppLink>;
  if (s.key === "terms") return <Terms s={s} year={year} open={open} />;
  if (s.key === "courses") return <Courses s={s} year={year} open={open} />;
  if (s.key === "accounts") return <Accounts s={s} open={open} />;
  if (s.key === "advisories" && s.file) return <div className="sm-actions"><ButtonLink size="small" href={s.file}>Download the Blackbaud file</ButtonLink>{open}</div>;
  return <div className="sm-actions">{open}</div>;
}

function Terms({ s, year, open }: { s: Step; year: string; open: ReactNode }) {
  const confirm = useConfirm();
  const refresh = useRefresh();
  const [missing, setMissing] = useState<string[] | null>(null);
  const [busy, setBusy] = useState("");
  if (s.state === "done") return <div className="sm-actions">{open}</div>;
  const preview = async () => {
    setBusy("preview");
    try {
      const ch = await api<any>(`/api/blackbaud/choices?year=${encodeURIComponent(year)}`);
      const have = new Set((ch.canvas_terms || []).map((t: any) => String(t.name).trim().toLowerCase()));
      setMissing(Object.keys(ch.term_dates || {}).filter((n) => !have.has(`${year} ${n}`.toLowerCase()) && ch.term_dates[n].begin));
    } catch (e) { err(e); } finally { setBusy(""); }
  };
  const make = async () => {
    if (!missing?.length || !(await confirm({ title: `Make ${plural(missing.length, "term")} in Canvas?`, body: missing.map((n) => `${year} ${n}`).join(", ") + ". Made as you, then matched to Blackbaud's terms.", yes: "Make them", no: "Not now" }))) return;
    setBusy("make");
    try { const r = await api<any>("/api/blackbaud/terms", { year, names: missing, confirm: true }); toast(r.made.length ? `Made ${r.made.join(", ")}.` : "Canvas had them already; they're matched."); refresh(); }
    catch (e) { err(e); } finally { setBusy(""); }
  };
  return <div className="sm-actions">
    {missing === null ? <Button size="small" busy={busy === "preview"} onClick={preview}>Preview</Button>
      : missing.length ? <><span className="u-small">Canvas doesn't have: {missing.map((n) => `${year} ${n}`).join(", ")}.</span>
        <Button size="small" variant="primary" busy={busy === "make"} onClick={make}>Make {plural(missing.length, "term")}</Button></>
      : <span className="u-small">Canvas has every term; match them on Blackbaud → Setup.</span>}
    {open}
  </div>;
}

function Courses({ s, year, open }: { s: Step; year: string; open: ReactNode }) {
  const confirm = useConfirm();
  const refresh = useRefresh();
  const [busy, setBusy] = useState("");
  const left: Record<string, number> = s.left || {};
  const total = Object.values(left).reduce((a, b) => a + b, 0);
  const compare = async () => {
    setBusy("compare");
    try { await api<any>("/api/rosters/compare", { year }); toast("Compared."); refresh(); }
    catch (e) { err(e); } finally { setBusy(""); }
  };
  const make = async () => {
    if (!(await confirm({ title: `Make ${plural(total, "change")} in Canvas?`, body: Object.entries(left).map(([k, n]) => `${n} ${KINDS[k] || k}`).join(", ") + ". Only the changes ticked by default, made as you. Enrollments to make inactive are never included here.", yes: "Make them", no: "Not now" }))) return;
    setBusy("make");
    try {
      const run = await api<any>(`/api/rosters/runs/${s.run_id}`);
      const applied = run.applied || {};
      const ids = (run.rows || []).filter((r: any) => r.default !== false && r.kind !== "drop" && !(applied[r.id] || {}).ok).map((r: any) => r.id);
      let out: any = { left: ids.length };
      for (let i = 0; i < 30 && out.left > 0; i++) out = await api<any>(`/api/rosters/runs/${s.run_id}/apply`, { rows: ids });
      const bad = Object.values(out.applied || {}).filter((a: any) => !a.ok).length;
      toast(bad ? `Made what could be made; ${plural(bad, "change")} didn't go through (see Courses & rosters).` : "Made.", { kind: bad ? "error" : undefined });
      refresh();
    } catch (e) { err(e); } finally { setBusy(""); }
  };
  return <div className="sm-actions">
    {s.state !== "waiting" ? <Button size="small" busy={busy === "compare"} onClick={compare}>{s.run_id ? "Compare again" : "Compare now"}</Button> : null}
    {total ? <><span className="u-small">{Object.entries(left).map(([k, n]) => `${n} ${KINDS[k] || k}`).join(", ")}.</span>
      <Button size="small" variant="primary" busy={busy === "make"} onClick={make}>Make {plural(total, "change")}</Button></> : null}
    {open}
  </div>;
}

function Accounts({ s, open }: { s: Step; open: ReactNode }) {
  const confirm = useConfirm();
  const refresh = useRefresh();
  const [busy, setBusy] = useState("");
  const ready: string[] = s.ready || [];
  const canvas: string[] = s.canvas || [];
  const check = async () => {
    setBusy("check");
    try { await api<any>("/api/lifecycle", { check: true }); toast("Checked."); refresh(); }
    catch (e) { err(e); } finally { setBusy(""); }
  };
  const make = async () => {
    if (!(await confirm({ title: `Make ${plural(ready.length, "account")}?`, body: "The Google (or JumpCloud) accounts Account changes has ready, with their units and groups. First passwords are shown on Account changes.", yes: "Make them", no: "Not now" }))) return;
    setBusy("make");
    try { await api<any>("/api/lifecycle/apply", { ids: ready }); toast("Made."); refresh(); }
    catch (e) { err(e); } finally { setBusy(""); }
  };
  const makeCanvas = async () => {
    if (!(await confirm({ title: `Make ${plural(canvas.length, "Canvas account")}?`, body: "Login their school email, SIS ID their Blackbaud ID, made in Canvas as you. Canvas is checked first, so none is made twice.", yes: "Make them", no: "Not now" }))) return;
    setBusy("canvas");
    try { const o = await api<any>("/api/admits/canvas", { action: "make", ids: canvas, confirm: true }); toast(`Made ${plural((o.made || []).filter((x: any) => x.ok).length, "Canvas account")}.`); refresh(); }
    catch (e) { err(e); } finally { setBusy(""); }
  };
  return <div className="sm-actions">
    <Button size="small" busy={busy === "check"} onClick={check}>Check again</Button>
    {ready.length ? <Button size="small" variant="primary" busy={busy === "make"} onClick={make}>Make {plural(ready.length, "account")}</Button> : null}
    {canvas.length ? <Button size="small" variant="primary" busy={busy === "canvas"} onClick={makeCanvas}>Make {plural(canvas.length, "Canvas account")}</Button> : null}
    {open}
  </div>;
}
