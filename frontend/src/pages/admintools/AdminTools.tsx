// Admin tools: where Canvas's "Admin tools" menu item lands. Each tool with
// where it stands from its last check (stored by Insights; nothing is read
// from Google, Blackbaud or Ravenna to draw this), and the other admin pages.
// Who gets in is decided on the server (insights/admin_tools.py).

import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { appName } from "../../lib/boot";
import { remember } from "../../shell/Find";
import { AppLink } from "../../shell/Shell";
import { Loading, Notice, PageHead, Sheet, Tag } from "../../ui/basics";
import "./admintools.css";

type Tool = { key: string; title: string; href: string; blurb: string; status?: string; tone?: "ok" | "todo" | "warn" | "quiet"; at?: string };
type View = { admin: boolean; tools: Tool[]; links: Tool[]; job: { at: string; ok: boolean; failed: string[] } | null };

const when = (s: string) => new Date(s).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const TONE = { ok: "green", todo: "amber", warn: "red", quiet: "ink" } as const;
const WORD = { ok: "Up to date", todo: "To do", warn: "Stopped", quiet: "Not set up" } as const;

function Card({ t }: { t: Tool }) {
  return (
    <li className="at-card">
      <AppLink href={t.href} className="at-title">{t.title}</AppLink>
      <p className="u-small">{t.blurb}</p>
      {t.status ? (
        <p className="at-status">
          {t.tone ? <Tag tone={TONE[t.tone]}>{WORD[t.tone]}</Tag> : null} {t.status}
          {t.at ? <span className="u-fine"> Checked {when(t.at)}.</span> : null}
        </p>
      ) : null}
    </li>
  );
}

export default function AdminTools() {
  const q = useQuery<View>({ queryKey: ["/api/admin-tools"], refetchInterval: 120_000 });
  useEffect(() => { document.title = `Admin tools · ${appName()}`; remember("Admin tools"); }, []);
  if (q.isPending) return <><PageHead kicker="Admin" title="Admin tools" /><Loading /></>;
  if (q.error) return <><PageHead kicker="Admin" title="Admin tools" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const { tools, links, job } = q.data;
  return (
    <>
      <PageHead kicker="Admin" title="Admin tools" />
      {job && !job.ok ? (
        <Notice tone="warn">The accounts job's last run ({when(job.at)}) didn't finish: {job.failed.join(", ")}. The tool's page says why.</Notice>
      ) : null}
      <Sheet hint="Where each tool stands from its last check. Open one to check again or make changes.">
        <ul className="at-grid">{tools.map((t) => <Card key={t.key} t={t} />)}</ul>
        {/* The other admin pages: in the same sheet, on the same columns, lighter than the tools above. */}
        {links.length ? <>
          <h2 className="at-also">Also for admins</h2>
          <ul className="at-grid at-links">{links.map((t) => <li key={t.key}><AppLink href={t.href} className="at-title">{t.title}</AppLink><p className="u-small">{t.blurb}</p></li>)}</ul>
        </> : null}
      </Sheet>
      {job?.ok ? <p className="u-fine">The accounts job last ran {when(job.at)}.</p> : null}
    </>
  );
}
