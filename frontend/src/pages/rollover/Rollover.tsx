// Course rollover: what next year's Canvas courses start with. Whoever runs
// Canvas sees every course and copies; teachers choose for their own. As the
// classic page (rollover.js).

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { api } from "../../lib/api";
import { useStored } from "../../lib/state";
import { remember } from "../../shell/Find";
import { Button, Check, Labelled, Loading, Notice, PageHead, Select, Sheet, Tag, TextInput, cx, plural } from "../../ui/basics";
import { AddToDocket, DocketTasks, useDocketTasks } from "../../ui/docket";
import { useConfirm } from "../../ui/overlay";
import { Review, Steps, useStep } from "../../ui/steps";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import "./rollover.css";
import { appName } from "../../lib/boot";
import { tasksChanged } from "../../ui/tasks";

const STATE: Record<string, [string, "amber" | "green" | "red" | undefined]> = {
  empty: ["Empty", "amber"], failed: ["Copy failed", "red"], copying: ["Copying", "amber"],
  copied: ["Copied", "green"], content: ["Has content", "green"], blueprint: ["Gets its blueprint", undefined], unknown: ["Couldn't check", undefined],
};
const StateTag = ({ s }: { s: string }) => <Tag tone={STATE[s]?.[1]}>{STATE[s]?.[0] || s}</Tag>;
const when = (iso?: string) => (iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "");

export default function Rollover() {
  const { tab } = useParams();
  const [year, setYear] = useStored("rv-year", "");
  const mine = tab === "mine";
  const key = `/api/rollover?${new URLSearchParams({ ...(year ? { year } : {}), ...(mine ? { view: "mine" } : {}) })}`;
  const q = useQuery<any>({ queryKey: [key], placeholderData: keepPreviousData });
  useEffect(() => { document.title = `Course rollover · ${appName()}`; remember("Course rollover"); }, []);
  const d = q.data;
  const yr = d?.year || "";
  const inDocket = useDocketTasks("rollover")[yr];
  return (
    <>
      <PageHead kicker="Course rollover" title={d?.manage && !mine ? "Every course" : "Your courses"}
        actions={<>
          {(d?.years || []).length > 1 ? <label className="u-row u-small">School year <Select auto value={yr} onChange={setYear} options={d.years.map((y: string) => [y, y] as [string, string])} /></label> : null}
          {d?.manage && !mine && yr ? <><DocketTasks tasks={inDocket} /><AddToDocket of={`rollover:${yr}`} /></> : null}
        </>} />
      {d?.manage ? <nav className="u-tabs" aria-label="Course rollover">
        <Link to="/rollover" aria-current={!mine ? "page" : undefined}>Every course</Link>
        <Link to="/rollover/mine" aria-current={mine ? "page" : undefined}>Your courses</Link>
      </nav> : null}
      {q.isPending ? <Loading label="Reading the year's courses from Canvas…" /> : q.error && !d ? <Notice tone="error">{(q.error as Error).message}</Notice>
        : !(d.years || []).length ? <div className="u-stack">
          <p className="rv-lede">Next year's Canvas courses start with the right content: last year's course, a teacher's own earlier course, or nothing, with due dates moved to the new term.</p>
          <Notice tone="warn">Courses & rosters hasn't been given a school year's Canvas terms yet (<a href="/blackbaud#setup">Blackbaud, Setup</a>). Rollover works on the courses in those terms.</Notice>
        </div>
        : <div className={cx(q.isPlaceholderData && "rv-busy")}>{d.manage && !mine ? <All d={d} queryKey={key} /> : <Mine d={d} queryKey={key} />}</div>}
    </>
  );
}

function source(c: any) {
  if (c.copy && c.state !== "failed") return `${c.copy.source_name || "an earlier course"}, ${c.copy.dates || ""}`;
  if (c.choice?.blank) return `Start blank (${c.choice.by || "teacher"}'s choice)`;
  if (c.choice?.source_id) return `${c.choice.source_name} (${c.choice.by || "teacher"}'s choice)`;
  if (c.default) return `${c.default.name}${c.default.term ? ` (${c.default.term})` : ""}, last year's`;
  if (c.state === "empty" || c.state === "failed") return "No earlier course has its code";
  return "";
}

function Settings({ d, queryKey }: { d: any; queryKey: string }) {
  const qc = useQueryClient();
  const s = d.settings;
  const askThis = s.ask && s.year === d.year;
  const [ask, setAsk] = useState(!!askThis);
  const [deadline, setDeadline] = useState(askThis ? s.deadline || "" : "");
  const [noDates, setNoDates] = useState(s.no_dates || "remove");
  const [busy, setBusy] = useState(false);
  return (
    <Sheet tone="setup" title={`How ${d.year}'s courses get their content`}>
      <div className="u-stack">
        <Check checked={ask} onChange={setAsk}>Ask teachers first: Courses & rosters leaves {d.year}'s new courses empty, and each teacher chooses here what theirs start with (their Home page asks them)</Check>
        <div className="u-form-grid">
          <Labelled label="Teachers choose by" hint="After this, copy the rest yourself: they start with last year's course.">{(i) => <TextInput id={i} type="date" value={deadline} onChange={setDeadline} />}</Labelled>
          <Labelled label="When a course has no start and end dates" hint="Otherwise due dates move from the old course's dates to the new one's.">{(i) => <Select id={i} value={noDates} onChange={setNoDates} options={[["remove", "Remove its dates"], ["keep", "Keep them as they were"]]} />}</Labelled>
        </div>
        <div className="u-row end"><Button busy={busy && "Saving…"} onClick={async () => {
          setBusy(true);
          try { const out = await api<any>("/api/rollover/settings", { year: d.year, ask, deadline, no_dates: noDates }); qc.setQueryData([queryKey], { ...d, settings: out.settings }); toast("Saved."); }
          catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
        }}>Save</Button></div>
      </div>
    </Sheet>
  );
}

const GROUP: Record<string, string> = { empty: "Still empty", failed: "Still empty", copying: "Copying now", copied: "Has content", content: "Has content",
  blueprint: "Gets its blueprint", unknown: "Couldn't check" };
const GROUPS = ["Still empty", "Copying now", "Has content", "Gets its blueprint", "Couldn't check"];

function All({ d, queryKey }: { d: any; queryKey: string }) {
  const qc = useQueryClient();
  const [step, go] = useStep("copy");
  const can = (c: any) => (c.state === "empty" || c.state === "failed") && !c.choice?.blank && (c.default || c.choice?.source_id);
  const asking = d.settings.ask && d.settings.year === d.year;
  const usual = () => new Set<number>(d.courses.filter((c: any) => can(c) && !(asking && !c.choice)).map((c: any) => c.id));
  const [picked, setPicked] = useStored<number[] | null>(`rv-picked:${d.year}`, null);
  const chosen = new Set<number>((picked || [...usual()]).filter((id) => d.courses.some((c: any) => c.id === id && can(c))));
  const setChosen = (n: Set<number>) => setPicked([...n]);
  const [busy, setBusy] = useState(false);
  const counts: Record<string, number> = {};
  d.courses.forEach((c: any) => { counts[c.state] = (counts[c.state] || 0) + 1; });
  const copyable = d.courses.filter(can);
  const list = d.courses.filter((c: any) => chosen.has(c.id));
  const theirs = list.filter((c: any) => c.choice?.source_id).length;
  const copy = async () => {
    setBusy(true);
    try {
      const out = await api<any>("/api/rollover/copy", { year: d.year, course_ids: [...chosen] });
      toast(`${plural(out.copied.length, "copy", "copies")} started${out.skipped.length ? `; ${out.skipped.length} skipped: ${out.skipped.map((s: any) => `${s.name || s.id} (${s.why})`).join("; ")}` : ""}. They take a few minutes: follow them in Running now, at the top, and you'll get a notification when they're done.`, { kind: out.skipped.length ? "error" : undefined });
      setPicked(null);
      tasksChanged();
      await qc.invalidateQueries({ queryKey: [queryKey] });
      go(null);
    } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
  };
  if (step) return (
    <Steps id="copy" label="Copy content into courses" leave={{ text: "Leave without copying", onLeave: () => go(null) }}
      steps={[
        { key: "pick", title: "Choose the courses", ready: chosen.size ? true : "Tick at least one course.", body: <div className="u-stack">
          <p className="u-muted">Empty courses that aren't getting a blueprint. Each gets its teacher's choice, or last year's course of the same code.{asking ? " Teachers who haven't chosen yet start unticked." : ""}</p>
          <Sheet flush>
            <DataTable id="rv-pick" rows={copyable} rowKey={(c: any) => String(c.id)} noun={["course", "courses"]} findText={(c: any) => `${c.name} ${c.code || ""} ${c.teachers.join(" ")}`} findLabel="Find a course or teacher"
              pick={{ has: (c: any) => chosen.has(c.id), label: (c: any) => `Copy into ${c.name}`, set: (rows: any[], on: boolean) => { const n = new Set(chosen); rows.forEach((c) => (on ? n.add(c.id) : n.delete(c.id))); setChosen(n); } }}
              columns={[
                { key: "n", label: "Course", rowHeader: true, sort: (c: any) => c.name, render: (c: any) => <><Hl>{c.name}</Hl><span className="u-fine u-line">{[c.code, c.term].filter(Boolean).join(", ")}</span></> },
                { key: "t", label: "Teachers", sort: (c: any) => c.teachers.join(", "), render: (c: any) => <Hl>{c.teachers.join(", ") || "—"}</Hl> },
                { key: "w", label: "Starts with", render: (c: any) => <span className="u-small">{source(c)}</span> },
              ]} />
          </Sheet>
        </div> },
        { key: "check", title: "Check and copy", body: <div className="u-stack">
          <Review items={[[`Courses to copy into`, list.length], ["With their teacher's choice", theirs], ["With last year's course of the same code", list.length - theirs]]}
            note={`Due dates move to ${d.year}'s dates${d.settings.no_dates === "keep" ? "; a course with no start and end dates keeps them as they were" : "; a course with no start and end dates has them removed"}. A copy brings pages, modules, assignments and files, never students or their work.`} />
          <Sheet flush title="Each course and what it starts with" tone="plain">
            <ul className="rv-review">{list.map((c: any) => <li key={c.id}><strong>{c.name}</strong> <span className="u-muted">{source(c)}</span></li>)}</ul>
          </Sheet>
        </div> },
      ]}
      finish={<Button variant="primary" busy={busy && "Starting the copies in Canvas…"} onClick={copy}>Copy into {plural(list.length, "course")}</Button>} />
  );
  return (
    <div className="u-stack">
      <p className="u-muted u-small">{plural(d.courses.length, "course")} in {d.year}'s Canvas terms{Object.keys(counts).length ? `: ${Object.entries(counts).map(([k, n]) => `${n} ${(STATE[k]?.[0] || k).toLowerCase()}`).join(", ")}` : ""}.</p>
      <Settings d={d} queryKey={queryKey} />
      <Sheet flush>
        <DataTable id="rv-all" rows={d.courses} rowKey={(c: any) => String(c.id)} noun={["course", "courses"]} findText={(c: any) => `${c.name} ${c.code || ""} ${c.teachers.join(" ")}`} findLabel="Find a course or teacher"
          group={{ of: (c: any) => GROUP[c.state] || "Couldn't check", order: GROUPS }}
          tools={<Button variant="primary" disabled={!copyable.length} onClick={() => go("pick")}>{copyable.length ? `Copy content into empty courses (${copyable.length})` : "No empty courses to copy into"}</Button>}
          columns={[
            { key: "n", label: "Course", rowHeader: true, sort: (c: any) => c.name, render: (c: any) => <><Hl>{c.name}</Hl><span className="u-fine u-line">{[c.code, c.term].filter(Boolean).join(", ")}</span></> },
            { key: "t", label: "Teachers", sort: (c: any) => c.teachers.join(", "), render: (c: any) => <Hl>{c.teachers.join(", ") || "—"}</Hl> },
            { key: "s", label: "Content", sort: (c: any) => Object.keys(STATE).indexOf(c.state), render: (c: any) => <><StateTag s={c.state} />{c.copy?.at ? <span className="u-fine u-line">by {c.copy.by || ""}, {when(c.copy.at)}{c.copy.via === "rosters" ? " (Courses & rosters)" : ""}</span> : null}</> },
            { key: "w", label: "Starts with", render: (c: any) => <span className="u-small">{source(c)}</span> },
          ]} />
      </Sheet>
      <p className="u-fine">Only empty courses (no modules or assignments) that aren't getting a blueprint can be copied into, so nothing is doubled. A copy brings the earlier course's pages, modules, assignments and files, never its students or their work.</p>
    </div>
  );
}

function Mine({ d, queryKey }: { d: any; queryKey: string }) {
  const s = d.settings;
  return (
    <div className="u-stack">
      <p className="rv-lede">{d.courses.length ? `Choose what each of your ${d.year} courses starts with. Due dates move to the new term.` : `You aren't teaching any ${d.year} courses in Canvas yet. They show here once they're made.`}
        {s.ask && s.year === d.year && s.deadline ? ` Choose by ${new Date(s.deadline + "T12:00:00").toLocaleDateString(undefined, { month: "long", day: "numeric" })}.` : ""}</p>
      <div className="rv-cards">{d.courses.map((c: any) => <Card key={c.id} d={d} c={c} queryKey={queryKey} />)}</div>
    </div>
  );
}

function Card({ d, c, queryKey }: { d: any; c: any; queryKey: string }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [choice, setChoice] = useState<any>(c.choice);
  const [busy, setBusy] = useState(false);
  const head = <><span>{c.name}</span><StateTag s={c.state} /></>;
  if (c.state === "copied" || c.state === "copying") return <Sheet title={head}><p>{c.state === "copied" ? "Copied from" : "Copying from"} {c.copy.source_name || "an earlier course"} ({c.copy.dates || ""}).</p></Sheet>;
  if (c.state === "content") return <Sheet title={head}><p className="u-muted">It already has content, so nothing will be copied into it.</p></Sheet>;
  if (c.state === "blueprint") return <Sheet title={head}><p className="u-muted">It gets the school's blueprint content.</p></Sheet>;
  const cur = choice ? (choice.blank ? "blank" : String(choice.source_id)) : "default";
  const opts: [string, string][] = [["default", "Last year's course of the same code (the school's choice)"],
    ...d.sources.slice().sort((a: any, b: any) => Number(b.code === c.code) - Number(a.code === c.code))
      .map((src: any) => [String(src.id), `${src.name} (${[...new Set([src.year, src.term].filter(Boolean))].join(", ")})${src.code === c.code ? ", same course" : ""}`] as [string, string]),
    ["blank", "Nothing: I'll start it from scratch"]];
  const pick = async (v: string) => {
    const before = choice;
    setChoice(v === "default" ? null : v === "blank" ? { blank: true } : { source_id: Number(v), source_name: d.sources.find((x: any) => String(x.id) === v)?.name });
    try {
      const body = v === "default" ? { default: true } : v === "blank" ? { source_id: 0 } : { source_id: Number(v) };
      const out = await api<any>("/api/rollover/choice", { year: d.year, course_id: c.id, ...body });
      setChoice(out.choice);
      toast("Saved.");
    } catch (e) { setChoice(before); toast((e as Error).message, { kind: "error" }); }
  };
  return (
    <Sheet title={head} hint={c.term || undefined}>
      <div className="u-stack">
        <fieldset className="rv-choices"><legend className="u-label">Start it with</legend>
          {opts.map(([v, t]) => <label key={v} className={cx("rv-choice", cur === v && "on")}><input type="radio" name={`rv-${c.id}`} checked={cur === v} onChange={() => pick(v)} /> <span>{t}</span></label>)}
        </fieldset>
        {choice?.source_id ? <div className="u-row end"><Button variant="primary" busy={busy && "Starting the copy in Canvas…"} onClick={async () => {
          if (!(await confirm({ title: `Copy ${choice.source_name || "that course"} into ${c.name} now?`, yes: "Copy it now", no: "Not yet" }))) return;
          setBusy(true);
          try { await api("/api/rollover/copy-mine", { year: d.year, course_id: c.id, source_id: choice.source_id }); await qc.invalidateQueries({ queryKey: [queryKey] }); tasksChanged(); toast("Copy started. It takes a few minutes: follow it in Running now, at the top."); }
          catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
        }}>Copy it now</Button></div> : null}
      </div>
    </Sheet>
  );
}
