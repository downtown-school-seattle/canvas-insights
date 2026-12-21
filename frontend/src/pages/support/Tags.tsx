// Differentiation tags across the school: who has each, where they're
// missing it, and renaming, merging, creating or deleting a tag in every
// course (in Canvas, as the viewer).

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../lib/api";
import { useStored } from "../../lib/state";
import { Button, Check, Labelled, Loading, Notice, Sheet, Tag, TextInput, cx, plural } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { usePanel } from "../../ui/panel";
import { SearchBox } from "../../ui/basics";

export function useCatalog() {
  return useQuery<any>({ queryKey: ["/api/support/tags"], staleTime: 5 * 60_000 });
}

export async function changeTag(studentId: number, tag: { set: string; name: string }, add: number[], remove: number[]) {
  return api<any>(`/api/support/students/${studentId}/tags`, { set: tag.set, name: tag.name, add, remove });
}

type Line = { ok: boolean; text: string };
const listed = (items: string[]) => (items.length <= 2 ? items.join(" and ") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`);

function Results({ lines }: { lines: Line[] }) {
  return lines.length ? <ul className="sp-results" aria-live="polite">{lines.map((l, i) => <li key={i} className={l.ok ? "ok" : "error"}>{l.text}</li>)}</ul> : null;
}
function centralLines(done: (ok: any[]) => string, results: any[]): Line[] {
  const ok = results.filter((r) => r.ok), bad = results.filter((r) => !r.ok);
  return [...(ok.length ? [{ ok: true, text: done(ok) }] : []), ...bad.map((r) => ({ ok: false, text: `${r.course}: ${r.message}` }))];
}

export function Tags() {
  const qc = useQueryClient();
  const q = useCatalog();
  const [search, setSearch] = useStored("sp-tag-q", "");
  const [gapsOnly, setGapsOnly] = useStored("sp-tag-gaps", false);
  const [lines, setLines] = useState<Line[]>([]);
  if (q.isPending) return <Loading label="Loading tags…" />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const cat = q.data;
  const t = search.trim().toLowerCase();
  const tags = cat.tags.filter((x: any) => (!gapsOnly || x.gaps) && (!t || x.label.toLowerCase().includes(t) || x.students.some((s: any) => s.name.toLowerCase().includes(t))));
  const withGaps = cat.tags.filter((x: any) => x.gaps).length;
  const central = async (path: string, body: unknown) => {
    const out = await api<any>(`/api/support/tags/${path}`, body);
    qc.setQueryData(["/api/support/tags"], out);
    qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/support/students") });
    return out;
  };
  const off = cat.courses_not_needing || [];
  const rule = [cat.active_only ? "courses that have ended or haven't started" : "", cat.skip_pattern ? `courses matching ${cat.skip_pattern}` : ""].filter(Boolean).join(" and ");
  return (
    <>
      <p className="sp-lede">{plural(cat.tags.length, "differentiation tag")} in current courses. {withGaps ? <strong>{plural(withGaps, "tag")} {withGaps === 1 ? "is" : "are"} missing</strong> : "None are missing"}{withGaps ? " for some students in some of their courses." : " for any student in any of their courses."}</p>
      {rule ? (
        <details className="sp-note"><summary>Gaps only count courses that need tags: not {rule}. {off.length ? `${plural(off.length, "course")} left out.` : "None are left out right now."}</summary>
          {off.length ? <ul>{off.map((c: any) => <li key={c.name}>{c.name} <span className="u-muted">{c.why}</span></li>)}</ul> : null}
          <p className="u-fine">Change this on the Settings page (Student support).</p></details>
      ) : <p className="u-fine">Every current course counts: a student missing a tag in any of their courses shows as a gap. Change this in Settings.</p>}
      <NewTag n={cat.courses_needing_tags} central={central} setLines={setLines} />
      <Results lines={lines} />
      <Sheet flush>
        <div className="u-table-tools"><SearchBox value={search} onChange={setSearch} label="Search tags or students" /><Check checked={gapsOnly} onChange={setGapsOnly}>Only tags with gaps</Check>
          <span className="u-table-count">{plural(tags.length, "tag")}</span></div>
        <div className="sp-tags">
          {tags.length ? tags.map((tag: any) => <TagCard key={tag.key} t={tag} names={cat.course_names} central={central} openAll={!!t && tags.length <= 3} />) : <p className="u-empty">No tags match.</p>}
        </div>
      </Sheet>
      <p className="u-fine">A tag counts as the same tag in every course when its tag set and name match. A gap isn't always a mistake: some tags only apply in some courses. Changes are made in Canvas as you, and Canvas only allows them where your role can manage differentiation tags; Canvas records who made each change.</p>
    </>
  );
}

function NewTag({ n, central, setLines }: { n: number; central: (p: string, b: unknown) => Promise<any>; setLines: (l: Line[]) => void }) {
  const [set, setSet] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <details className="u-sheet sp-new">
      <summary className="u-sheet-h">New tag</summary>
      <div className="u-sheet-body u-stack">
        <p className="u-muted u-small">Made in every course that needs tags, so teachers see the same tag everywhere. Leave the set empty for a tag on its own.</p>
        <div className="u-row" style={{ alignItems: "flex-end" }}>
          <Labelled label="Tag set">{(i) => <TextInput id={i} value={set} onChange={setSet} maxLength={255} placeholder="Optional, e.g. Reading support" />}</Labelled>
          <Labelled label="Tag">{(i) => <TextInput id={i} value={name} onChange={setName} maxLength={255} placeholder="e.g. Extended time" />}</Labelled>
          <Button variant="primary" busy={busy && "Creating…"} onClick={async () => {
            if (!name.trim()) { setLines([{ ok: false, text: "Give the tag a name." }]); return; }
            setBusy(true);
            try { const res = await central("create", { set: set.trim(), name: name.trim() }); setLines(centralLines((ok) => `Created ${name.trim()} in ${plural(ok.length, "course")}. Add students from their page, or here once someone has it.`, res.results)); setName(""); }
            catch (e) { setLines([{ ok: false, text: (e as Error).message }]); } finally { setBusy(false); }
          }}>Create in {plural(n, "course")}</Button>
        </div>
      </div>
    </details>
  );
}

function TagCard({ t, names, central, openAll }: { t: any; names: Record<string, string>; central: (p: string, b: unknown) => Promise<any>; openAll: boolean }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [, open] = usePanel();
  const [lines, setLines] = useState<Line[]>([]);
  const [busy, setBusy] = useState("");
  const [name, setName] = useState(t.name);
  const [setName2, setSetName2] = useState(t.set);
  const gapped = t.students.filter((s: any) => s.missing_from.length);
  const fill = async (students: any[], label: string) => {
    setBusy(label);
    const out: Line[] = [];
    for (const s of students) {
      try {
        const body = await changeTag(s.student_id, t, s.missing_from, []);
        const ok = body.results.filter((r: any) => r.ok);
        if (ok.length) out.push({ ok: true, text: `${s.name}: added ${t.label} in ${listed(ok.map((r: any) => r.course))}.` });
        body.results.filter((r: any) => !r.ok).forEach((r: any) => out.push({ ok: false, text: `${s.name}: ${r.course}: ${r.message}` }));
      } catch (e) { out.push({ ok: false, text: `${s.name}: ${(e as Error).message}` }); }
    }
    setLines(out);
    setBusy("");
    qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/support/") });
  };
  const run = async (label: string, fn: () => Promise<Line[]>) => {
    setBusy(label);
    try { setLines(await fn()); } catch (e) { setLines([{ ok: false, text: (e as Error).message }]); } finally { setBusy(""); }
  };
  return (
    <details className={cx("sp-tag", t.gaps && "gaps")} open={openAll || undefined}>
      <summary>
        <strong className="u-grow">{t.label}</strong>
        <span className="u-muted u-small">{plural(t.students.length, "student")}, in {plural(t.course_count, "course")}</span>
        {t.gaps ? <Tag tone="amber">{plural(t.gaps, "student")} missing it in some courses</Tag> : <Tag tone="green">Consistent</Tag>}
      </summary>
      <div className="sp-tag-body u-stack">
        {t.students.length ? (
          <ul className="sp-tag-students">{t.students.map((s: any) => (
            <li key={s.student_id}>
              <button type="button" className="u-btn quiet small" onClick={() => open(`student:${s.student_id}`)}>{s.name}</button>
              <span className="u-muted u-small">in {s.in.length} of {plural(s.in.length + s.missing_from.length, "course")}</span>
              {s.missing_from.length ? <span className="u-small sp-missing">not in {listed(s.missing_from.map((c: number) => names[c] || "a course"))}</span> : null}
              {s.missing_from.length ? <Button variant="quiet" size="small" busy={busy === "s" + s.student_id && "Adding…"} onClick={() => fill([s], "s" + s.student_id)}>Add in {plural(s.missing_from.length, "more course")}</Button> : null}
            </li>
          ))}</ul>
        ) : <p className="u-muted u-small">No students have this tag yet.</p>}
        {gapped.length > 1 ? <div><Button busy={busy === "all" && "Adding…"} onClick={() => fill(gapped, "all")}>Add for all {gapped.length} students in every course they take</Button></div> : null}
        <details className="sp-manage"><summary>Rename or delete this tag</summary>
          <div className="u-stack" style={{ marginTop: 8 }}>
            <div className="u-row"><TextInput value={name} onChange={setName} maxLength={255} aria-label={`New name for ${t.label}`} style={{ width: 240 }} />
              <Button busy={busy === "rename" && "Renaming…"} disabled={!name.trim() || name.trim() === t.name} onClick={() => run("rename", async () => {
                const out = await central("rename", { key: t.key, name: name.trim() });
                const merged = out.results.filter((r: any) => r.ok && r.merged).length;
                return centralLines((ok) => `Renamed to ${name.trim()} in ${plural(ok.length, "course")}${merged ? ` (merged into the existing tag in ${plural(merged, "course")})` : ""}.`, out.results);
              })}>Rename</Button></div>
            <p className="u-hint">Renames this tag in every course. If a course already has a tag with that name{t.set && t.set !== t.name ? ` in ${t.set}` : ""}, its students move into it.</p>
            {t.set && t.set.toLowerCase() !== t.name.toLowerCase() ? (
              <div className="u-row"><TextInput value={setName2} onChange={setSetName2} maxLength={255} aria-label={`New name for the tag set ${t.set}`} style={{ width: 240 }} />
                <Button busy={busy === "set" && "Renaming…"} disabled={!setName2.trim() || setName2.trim() === t.set} onClick={() => run("set", async () => {
                  const out = await central("rename-set", { set: t.set, new_set: setName2.trim() });
                  return centralLines((ok) => `Renamed the set to ${setName2.trim()} in ${plural(ok.length, "course")}, for every tag in it.`, out.results);
                })}>Rename set</Button></div>
            ) : null}
            <div className="u-row end"><Button variant="danger" busy={busy === "del" && "Deleting…"} onClick={async () => {
              if (!(await confirm({ title: `Delete ${t.label}?`, body: `From ${plural(t.course_count, "course")}${t.students.length ? `, taking it away from ${plural(t.students.length, "student")}` : ""}. Insights can't undo this; it would have to be added again.`, yes: "Delete it", no: "Keep it", danger: true }))) return;
              run("del", async () => { const out = await central("delete", { key: t.key, confirm: t.course_count }); return centralLines((ok) => `Deleted ${t.label} from ${plural(ok.length, "course")}.`, out.results); });
            }}>Delete from {plural(t.course_count, "course")}…</Button></div>
          </div>
        </details>
        <Results lines={lines} />
      </div>
    </details>
  );
}
