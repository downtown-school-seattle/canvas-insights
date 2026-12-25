// Course catalog editor: title, introduction, what's in it, and a public
// link for families. As the classic page (catalog.js).

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { useUnsavedGuard } from "../../lib/state";
import { remember } from "../../shell/Find";
import { Button, Check, Labelled, Loading, Notice, PageHead, Sheet, Tag, TextArea, TextInput, plural } from "../../ui/basics";
import { AddToDocket, DocketTasks, useDocketTasks } from "../../ui/docket";
import { useConfirm } from "../../ui/overlay";
import { toast } from "../../ui/toast";
import "./catalog.css";
import { appName } from "../../lib/boot";

const KEY = "/api/catalog";

export default function Catalog() {
  const q = useQuery<any>({ queryKey: [KEY] });
  const year = /^\d{4}-\d{2}$/.test(q.data?.config.year || "") ? q.data.config.year : "next";
  const inDocket = useDocketTasks("catalog")[year];
  useEffect(() => { document.title = `Course catalog · ${appName()}`; remember("Course catalog"); }, []);
  return (
    <>
      <PageHead kicker="Course catalog" title="Course catalog" actions={<><DocketTasks tasks={inDocket} />{q.data ? <AddToDocket of="catalog:" id={year} /> : null}<a className="u-btn primary" href="/catalog/view" target="_blank" rel="noopener">Open the catalog</a></>} />
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : <Editor key={q.data.config.updated_at || "x"} data={q.data} />}
    </>
  );
}

function Editor({ data }: { data: any }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const cfg = data.config;
  const [title, setTitle] = useState(cfg.title);
  const [year, setYear] = useState(cfg.year);
  const [intro, setIntro] = useState(cfg.intro);
  const [hiddenS, setHiddenS] = useState<Set<string>>(() => new Set(cfg.hidden_subjects));
  const [hiddenC, setHiddenC] = useState<Set<string>>(() => new Set(cfg.hidden_courses.map((c: string) => c.toLowerCase())));
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState("");
  useUnsavedGuard(dirty);
  const mark = () => setDirty(true);
  const toggle = (set: Set<string>, k: string, on: boolean, put: (s: Set<string>) => void) => { const n = new Set(set); if (on) n.delete(k); else n.add(k); put(n); mark(); };
  const save = async (extra?: object, what = "save") => {
    setBusy(what);
    try {
      const out = await api(KEY, { title, year, intro, hidden_subjects: [...hiddenS], hidden_courses: [...hiddenC], ...(extra || {}) });
      setDirty(false);
      qc.setQueryData([KEY], out);
      toast(what === "new" ? "A new link is ready; the old one has stopped working." : what === "off" ? "The link is off." : "Saved.");
    } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  const missing = data.departments.flatMap((d: any) => d.courses.filter((c: any) => !c.description && !hiddenC.has(c.code.toLowerCase()) && !hiddenS.has(d.id)));
  const total = data.departments.reduce((n: number, d: any) => n + d.courses.length, 0);
  const link = data.public_url;
  return (
    <div className="u-stack">
      <p className="ct-lede">The program of studies, made from the 4-year planner's course list and each course's description and units in Scope & sequence. Print it as a PDF, or share a link families can read without signing in.</p>
      <p className="u-muted u-small">{total} courses in {plural(data.departments.length, "department")}{cfg.updated_at ? `. Last changed by ${cfg.updated_by}.` : "."}</p>
      <Sheet title="Cover">
        <div className="u-stack">
          <div className="u-form-grid">
            <Labelled label="Title">{(i) => <TextInput id={i} value={title} maxLength={120} onChange={(v) => { setTitle(v); mark(); }} />}</Labelled>
            <Labelled label="For the school year">{(i) => <TextInput id={i} value={year} placeholder="2027-28" onChange={(v) => { setYear(v); mark(); }} style={{ width: 140 }} />}</Labelled>
          </div>
          <Labelled label="Introduction" wide>{(i) => <TextArea id={i} rows={6} maxLength={6000} value={intro} onChange={(v) => { setIntro(v); mark(); }} placeholder="A welcome, how course choices work, who to ask… Leave a blank line between paragraphs." />}</Labelled>
        </div>
      </Sheet>
      <Sheet title="What's in it" hint="Untick a department or course to leave it out. Courses not offered, or taken before students join, are already left out (4-year planner settings).">
        <div className="u-stack">
          {missing.length ? <Notice tone="warn">{plural(missing.length, "course")} in the catalog {missing.length === 1 ? "has" : "have"} no description yet: {missing.slice(0, 6).map((c: any) => c.name).join(", ")}{missing.length > 6 ? "…" : ""}. Teachers write them on their <a href="/curriculum">Scope & sequence</a> course page.</Notice> : null}
          {data.departments.map((d: any) => (
            <div key={d.id} className="ct-dept">
              <input type="checkbox" className="ct-pick" checked={!hiddenS.has(d.id)} aria-label={`Include ${d.name}`} onChange={(e) => toggle(hiddenS, d.id, e.target.checked, setHiddenS)} />
              <details open={data.departments.length < 4}>
                <summary><strong>{d.name}</strong> <span className="u-muted u-small">{plural(d.courses.length, "course")}</span></summary>
                <ul className="ct-courses">{d.courses.map((c: any) => (
                  <li key={c.code}><Check checked={!hiddenC.has(c.code.toLowerCase())} onChange={(v) => toggle(hiddenC, c.code.toLowerCase(), v, setHiddenC)}>{c.name} <span className="u-muted">({c.code})</span></Check>
                    {c.description ? null : <Tag tone="amber">No description</Tag>}</li>
                ))}</ul>
              </details>
            </div>
          ))}
        </div>
      </Sheet>
      <Sheet title="A link for families" hint="Anyone with the link can read the catalog (and nothing else) without signing in.">
        {link ? <div className="u-stack">
          <p className="ct-link"><a href={link} target="_blank" rel="noopener">{link}</a></p>
          <div className="u-row">
            <Button onClick={async () => { try { await navigator.clipboard.writeText(link); toast("Copied the link."); } catch { toast("Your browser blocked copying.", { kind: "error" }); } }}>Copy the link</Button>
            <Button variant="quiet" busy={busy === "new" && "Making…"} onClick={async () => { if (await confirm({ title: "Make a new link?", body: "The old one stops working for anyone who has it.", yes: "Make a new link", no: "Keep this one" })) save({ link: "new" }, "new"); }}>Make a new link</Button>
            <Button variant="quiet" busy={busy === "off" && "Turning off…"} onClick={async () => { if (await confirm({ title: "Turn the link off?", body: "Families with it won't be able to open the catalog.", yes: "Turn it off", no: "Keep it on" })) save({ link: "off" }, "off"); }}>Turn the link off</Button>
          </div>
        </div> : <Button busy={busy === "new" && "Making…"} onClick={() => save({ link: "new" }, "new")}>Make a public link</Button>}
      </Sheet>
      <div className="ct-save">{dirty ? <span className="u-muted u-small" role="status">Not saved yet.</span> : null}<Button variant="primary" disabled={!dirty} busy={busy === "save" && "Saving…"} onClick={() => save()}>Save</Button></div>
    </div>
  );
}
