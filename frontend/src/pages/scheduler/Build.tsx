import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api, queryClient } from "../../lib/api";
import { shortDate, when } from "../../lib/time";
import { Button, ButtonLink, Figure, Figures, Issues, Labelled, Loading, Notice, NumberInput, Progress, Sheet, Tag, TextInput, pct, plural } from "../../ui/basics";
import * as I from "../../ui/icons";
import { Popover, Tip, useConfirm } from "../../ui/overlay";
import { DataTable } from "../../ui/table";
import { toast } from "../../ui/toast";
import { useAdjust, type Run } from "./adjust";
import { useSched, type RunMeta } from "./data";
import { RoomGrid, RunPanel, SectionsBoard, StudentsView, TeacherGrid, UnmetView } from "./RunViews";
import { usePanel, WithPanel } from "../../ui/panel";
import { TaskRow, tasksChanged, useTasks, type Task } from "../../ui/tasks";

export function Build() {
  const { D, qs, send } = useSched();
  const nav = useNavigate();
  const stops = D.issues.filter((i) => i.level === "stop");
  const [name, setName] = useState("");
  const [secs, setSecs] = useState<number | "">(D.setup.options.time_limit);
  const [building, setBuilding] = useState<{ started: number; limit: number } | null>(null);
  const [now, setNow] = useState(Date.now());
  const [err, setErr] = useState("");
  useEffect(() => {
    if (!building) return;
    const t = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(t);
  }, [building]);
  // Builds run on the server (insights-tasks job): this page only follows along, and any build still going
  // (this person's, or anyone's, for admins) shows here when the page is opened again.
  const all = useTasks().data?.tasks || [];
  const builds = all.filter((t: Task) => t.kind === "build" && (t.state === "running" || t.state === "queued" || t.mine));
  const finished = builds.filter((t) => t.state === "done").map((t) => t.id).join(",");
  useEffect(() => {   // a build that finished on the server joins the list below
    if (finished) queryClient.invalidateQueries({ predicate: (q) => String(q.queryKey[0] || "").startsWith("/api/scheduler") });
  }, [finished]);
  const go = async () => {
    const limit = Number(secs) || D.setup.options.time_limit;
    setErr("");
    setBuilding({ started: Date.now(), limit });
    try {
      const out = await send<{ run?: Run; task?: Task }>("/api/scheduler/build", { name, time_limit: limit });
      tasksChanged();
      if (out.run) {
        toast(`Built ${out.run.name}.`);
        nav(`/scheduler/run/${encodeURIComponent(out.run.id)}/grid${qs}`);
      } else toast("Building on the server. Follow it here or in Running now; you'll get a notification when it's done.");
    } catch (e) { setErr((e as Error).message); } finally { setBuilding(null); }
  };
  const elapsed = building ? Math.round((now - building.started) / 1000) : 0;

  return (
    <>
      <Sheet title="Build a schedule" hint="Places every section in a block with a teacher, puts each student in sections for as many of their requests as fit, covers study hall, then gives each section a room. Each build is kept, so you can change something and compare, or adjust one by hand.">
        <div className="u-stack">
          <Issues items={stops} />
          <div className="u-row" style={{ alignItems: "flex-end" }}>
            <Labelled label="Name">{(i) => <TextInput id={i} value={name} placeholder={`Build ${D.runs.length + 1}`} maxLength={80} onChange={setName} />}</Labelled>
            <Labelled label="Seconds">{(i) => <NumberInput id={i} min={10} max={D.max_time} value={secs} onChange={setSecs} />}</Labelled>
            <Button variant="primary" disabled={stops.length > 0} busy={building ? "Building…" : false} onClick={go}>Build the schedule</Button>
          </div>
          {building && !builds.some((t) => t.state !== "done" && t.state !== "failed") ? <Progress value={Math.min(elapsed, building.limit)} max={building.limit}
            label={elapsed < building.limit ? `Placing sections, teachers and students together: ${elapsed} of up to ${building.limit} seconds.` : "Finishing up…"} /> : null}
          {builds.map((t) => <TaskRow key={t.id} t={t} />)}
          <p className="u-fine">{D.max_time > 90 ? `Builds run on the server for up to ${Math.round(D.max_time / 60)} minutes: you can close this page, and you'll get a notification when one is done.` : "Builds run for up to 90 seconds while this page waits. Once IT adds the tasks job (setup.py tasks), they run on the server for up to 10 minutes."}</p>
          {err ? <Notice tone="error">{err}</Notice> : null}
        </div>
      </Sheet>
      <RunsTable runs={D.runs} />
    </>
  );
}

function RunsTable({ runs }: { runs: RunMeta[] }) {
  const { qs } = useSched();
  const nav = useNavigate();
  return (
    <Sheet flush title="Builds">
      <DataTable id="sched-runs" rows={runs} rowKey={(r) => r.id} empty="None yet." noun={["build", "builds"]}
        onOpen={(r) => nav(`/scheduler/run/${encodeURIComponent(r.id)}/grid${qs}`)}
        columns={[
          { key: "n", label: "Build", rowHeader: true, render: (r) => <span className="u-row" style={{ gap: 6 }}>
            <Link to={`/scheduler/run/${encodeURIComponent(r.id)}/grid${qs}`}>{r.name}</Link>
            {r.chosen ? <Tag tone="green">Chosen</Tag> : null}
            {r.adjusted ? <Tag tone="ink">{plural(r.adjusted, "hand change")}</Tag> : null}
            {["infeasible", "error", "timeout"].includes(r.status) ? <Tag tone="red">No schedule</Tag> : null}</span> },
          { key: "m", label: "Requests met", num: true, sort: (r) => (r.stats.met + r.stats.alternates) / Math.max(1, r.stats.requests), render: (r) => r.stats.requests ? <>{pct(r.stats.met + r.stats.alternates, r.stats.requests)}{r.stats.alternates ? <span className="u-fine"> ({r.stats.alternates} alternates)</span> : null}</> : "" },
          { key: "e", label: "Everything they asked", num: true, sort: (r) => r.stats.students_complete || 0, render: (r) => r.stats.students ? `${r.stats.students_complete} of ${r.stats.students}` : "" },
          { key: "u", label: "Required not met", num: true, sort: (r) => r.stats.unmet_required || 0, render: (r) => r.stats.requests ? (r.stats.unmet_required ? <Tag tone="red">{r.stats.unmet_required}</Tag> : "0") : "" },
          { key: "s", label: "Sections", num: true, render: (r) => r.stats.sections || "" },
          { key: "w", label: "When", sort: (r) => r.at, render: (r) => <span className="u-small">{shortDate(r.at)}, {r.by}</span> },
        ]} />
    </Sheet>
  );
}

const VIEWS: [string, string][] = [["grid", "By teacher"], ["rooms", "By room"], ["students", "Students"], ["unmet", "Not met"], ["sections", "Sections"], ["changes", "Hand changes"]];

export function Run() {
  const { id = "", view = "grid" } = useParams();
  const { qs } = useSched();
  const q = useQuery<Run>({ queryKey: ["/api/scheduler/runs/" + encodeURIComponent(id)], staleTime: 60_000 });
  if (q.isPending) return <Loading label="Loading the build…" />;
  if (q.error) return <><Notice tone="error">{(q.error as Error).message}</Notice><Link to={"/scheduler/build" + qs}>Back to builds</Link></>;
  return <RunView run={q.data!} view={view} />;
}

function RunView({ run, view }: { run: Run; view: string }) {
  const { qs, locked } = useSched();
  const res = run.result || ({} as Run["result"]);
  const adj = useAdjust(run);
  const [panel, open, close] = usePanel();
  const back = <p><Link className="u-btn quiet" to={"/scheduler/build" + qs}>← Builds</Link></p>;
  if (!(res.sections || []).length) {
    return <>{back}<Sheet title="No schedule" hint={res.message}>{res.reasons?.length ? <ul>{res.reasons.map((x, i) => <li key={i}>{x}</li>)}</ul> : null}</Sheet><RunActions run={run} /></>;
  }
  const st = res.stats;
  const o = run.original_stats;
  const d = (k: string) => (o && typeof o[k] === "number" && typeof st[k] === "number" ? Math.round((st[k] - o[k]) * 10) / 10 : null);
  const cur = VIEWS.find((v) => v[0] === view)?.[0] || "grid";
  const canEdit = !locked;

  return (
    <WithPanel panel={panel ? <RunPanel run={run} adj={adj} which={panel} onClose={close} open={open} canEdit={canEdit} /> : null}>
      {back}
      <div className="u-row between" style={{ alignItems: "flex-start" }}>
        <div>
          <h2 className="u-section-h" style={{ marginTop: 0 }}>{run.name} {run.chosen ? <Tag tone="green">Chosen</Tag> : null}</h2>
          <p className="u-muted u-small" style={{ margin: 0 }}>Built {when(run.at)} by {run.by}. {res.message} {st.seconds ? `Took ${Math.round(st.seconds)} seconds.` : ""}</p>
        </div>
        {canEdit ? (
          <div className="u-row sc-undo">
            <Tip text={adj.canUndo ? `Undo: ${adj.lastLabel} (Ctrl Z)` : "Nothing to undo"}><span><Button variant="quiet" icon aria-label="Undo" disabled={!adj.canUndo || adj.busy} onClick={adj.undo}><I.Undo /></Button></span></Tip>
            <Tip text={adj.canRedo ? `Redo: ${adj.nextLabel} (Ctrl Shift Z)` : "Nothing to redo"}><span><Button variant="quiet" icon aria-label="Redo" disabled={!adj.canRedo || adj.busy} onClick={adj.redo}><I.Redo /></Button></span></Tip>
            {adj.busy ? <span className="u-busy-dot" aria-label="Saving" /> : null}
            <ChangesPop run={run} />
          </div>
        ) : null}
      </div>
      <Figures>
        <Figure value={pct(st.met + st.alternates, st.requests)} label="of requests met" />
        <Figure value={`${st.students_complete} of ${st.students}`} label="students got everything" delta={d("students_complete")} />
        <Figure value={st.unmet_required} label="required not met" hot={st.unmet_required > 0} delta={d("unmet_required") ? -d("unmet_required")! : null} />
        <Figure value={st.alternates} label="alternates used" />
        <Figure value={st.sections} label="sections" />
        <Figure value={st.average_size} label="average size" />
      </Figures>
      {res.warnings?.length ? <details className="sc-warns"><summary>{plural(res.warnings.length, "thing")} to look at</summary><Issues items={res.warnings.map((w) => ({ level: "warn", text: w }))} /></details> : null}
      <nav className="u-tabs u-subtabs" aria-label="Views of this build">
        {VIEWS.map(([k, t]) => (
          <Link key={k} to={`/scheduler/run/${encodeURIComponent(run.id)}/${k}${qs}`} aria-current={k === cur ? "page" : undefined}>
            {t}{k === "unmet" ? <span className="u-count">{st.unmet}</span> : k === "changes" && run.adjustments?.length ? <span className="u-count">{run.adjustments.length}</span> : null}
          </Link>
        ))}
      </nav>
      {canEdit && (cur === "grid" || cur === "sections") ? <p className="u-hint sc-dnd-hint">{cur === "grid" ? "Drag a section to another block in its teacher's row (or open it to choose). Blocks that can't take it are struck through as you drag." : "Drag students to another section of the same course. Click several to move them together."} Every change is saved, with Undo.</p> : null}
      {cur === "rooms" ? <RoomGrid res={res} open={open} />
        : cur === "students" ? <StudentsView run={run} open={open} selected={panel} />
        : cur === "unmet" ? <UnmetView run={run} adj={adj} open={open} canEdit={canEdit} />
        : cur === "sections" ? <SectionsBoard run={run} adj={adj} open={open} canEdit={canEdit} />
        : cur === "changes" ? <ChangesList run={run} />
        : <TeacherGrid run={run} adj={adj} open={open} canEdit={canEdit} selected={panel} />}
      <RunActions run={run} />
    </WithPanel>
  );
}

function ChangesPop({ run }: { run: Run }) {
  const n = run.adjustments?.length || 0;
  if (!n) return null;
  return (
    <Popover label="Hand changes" trigger={<Button variant="quiet" size="small">{plural(n, "hand change")}</Button>}>
      <ChangesList run={run} short />
    </Popover>
  );
}

function ChangesList({ run, short }: { run: Run; short?: boolean }) {
  const list = (run.adjustments || []).slice().reverse();
  if (!list.length) return <Sheet title="No hand changes" hint="This build is as the scheduler made it. Drag sections on By teacher, or students on Sections, to adjust it." />;
  const body = <ol className="sc-changes" reversed>{(short ? list.slice(0, 8) : list).map((a, i) => <li key={i}><span>{a.what}</span><span className="u-fine">{when(a.at)}, {a.by}</span></li>)}</ol>;
  return short ? body : <Sheet title={plural(list.length, "hand change")} hint="Newest first. Exports and comparisons use the build as it is now.">{body}</Sheet>;
}

function RunActions({ run }: { run: Run }) {
  const { send, qs, locked } = useSched();
  const nav = useNavigate();
  const confirm = useConfirm();
  const [rename, setRename] = useState(run.name);
  const [busy, setBusy] = useState("");
  const base = "/api/scheduler/runs/" + encodeURIComponent(run.id);
  const has = (run.result?.sections || []).length > 0;
  const act = async (label: string, path: string, body: Record<string, unknown>, after?: (out: any) => void) => {
    setBusy(label);
    try { const out = await send<any>(path, body); toast(out.message || "Saved."); after?.(out); }
    catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  return (
    <Sheet title="This build">
      <div className="u-stack">
        {has ? (
          <div className="u-row">
            <span className="u-small">Download for the information system:</span>
            <ButtonLink href={base + "/export/sections.csv"} download="">Sections</ButtonLink>
            <ButtonLink href={base + "/export/enrollments.csv"} download="">Student enrollments</ButtonLink>
            <ButtonLink variant="quiet" href={base + "/export/grid.csv"} download="">Master grid</ButtonLink>
          </div>
        ) : null}
        {has ? <p className="u-hint">Column names follow the Export tab. Import sections first, then enrollments.</p> : null}
        {has ? <BbCheck runId={run.id} /> : null}
        {!locked ? (
          <div className="u-row">
            {has ? <Button variant={run.chosen ? "default" : "primary"} busy={busy === "choose"} onClick={() => act("choose", base + "/update", { chosen: !run.chosen })}>{run.chosen ? `Chosen for ${run.year}` : "Choose this build"}</Button> : null}
            {has ? <Button busy={busy === "pin" && "Pinning…"} title="Keep every section's block, teacher and room; then change something and build again" onClick={() => act("pin", base + "/pin", {})}>Pin these sections for the next build</Button> : null}
            <TextInput value={rename} onChange={setRename} aria-label="Name" maxLength={80} className="sc-rename" />
            <Button variant="quiet" disabled={!rename.trim() || rename === run.name} busy={busy === "rename"} onClick={() => act("rename", base + "/update", { name: rename })}>Rename</Button>
            <Button variant="danger" onClick={async () => {
              if (!(await confirm({ title: `Delete ${run.name}?`, body: "The build and its hand changes go. The setup it was built from stays on Versions.", yes: "Delete", danger: true }))) return;
              act("delete", base + "/delete", {}, () => nav("/scheduler/build" + qs));
            }}>Delete</Button>
          </div>
        ) : null}
      </div>
    </Sheet>
  );
}

export function BbCheck({ runId }: { runId: string }) {
  const [busy, setBusy] = useState(false);
  const [out, setOut] = useState<any>(null);
  const [err, setErr] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  const run = async () => {
    setBusy(true); setErr("");
    try { setOut(await api("/api/scheduler/runs/" + encodeURIComponent(runId) + "/blackbaud-check")); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div ref={ref} className="u-stack" aria-live="polite">
      <div><Button busy={busy && "Checking…"} onClick={run} title="Check the files against what Blackbaud's Data import needs (read only)">Ready for Blackbaud?</Button></div>
      {err ? <Notice tone="error">{err}</Notice> : null}
      {out ? (
        <Notice tone={out.errors ? "error" : out.warnings ? "warn" : "ok"}>
          <div>
            <strong>{out.errors ? `${plural(out.errors, "thing")} to fix before importing${out.warnings ? `, and ${plural(out.warnings, "thing")} to check` : ""}.`
              : `Ready to import${out.warnings ? `, with ${plural(out.warnings, "thing")} to check` : ""}: ${plural(out.sections, "section")}, ${plural(out.students, "student")}.`}</strong>
            {out.problems?.length ? <ul>{out.problems.map((p: any, i: number) => <li key={i}><strong>{p.level === "error" ? "Fix: " : "Check: "}</strong>{p.text}{p.items?.length ? <span className="u-muted"> {p.items.join(", ")}{p.more ? ` and ${p.more} more` : ""}</span> : null}</li>)}</ul> : null}
            <p className="u-fine">{out.checked_blackbaud ? "Names were checked against Blackbaud (read only)." : "Connect Blackbaud to also check the school year, level, terms and course codes against it."}</p>
          </div>
        </Notice>
      ) : null}
    </div>
  );
}
