// Every change Insights made in Canvas and Blackbaud, in one list: when,
// who, from which part of Insights (where its own record and undo are).

import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { remember } from "../../shell/Find";
import { AppLink } from "../../shell/Shell";
import { Loading, Notice, PageHead, Sheet, Tag } from "../../ui/basics";
import { Segmented } from "../../ui/pick";
import { DataTable, Hl } from "../../ui/table";
import { appName } from "../../lib/boot";

const when = (s: string) => new Date(s).toLocaleString(undefined, { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" });

export default function History() {
  const q = useQuery<any>({ queryKey: ["/api/history"], refetchInterval: 60_000 });
  const [sys, setSys] = useState<string>("all");
  useEffect(() => { document.title = `Changes in Canvas and Blackbaud · ${appName()}`; remember("Changes in Canvas and Blackbaud"); }, []);
  if (q.isPending) return <><PageHead kicker="Records" title="Changes in Canvas and Blackbaud" /><Loading /></>;
  if (q.error) return <><PageHead kicker="Records" title="Changes in Canvas and Blackbaud" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const rows = q.data.changes.filter((r: any) => sys === "all" || r.system === sys);
  return (
    <>
      <PageHead kicker="Records" title="Changes in Canvas and Blackbaud" />
      <Sheet flush hint="Every change Insights made outside itself, by whoever made it, as soon as Canvas or Blackbaud accepted it. Messages aren't listed. Undo, where a part has one, is on that part's own page.">
        <DataTable id="hist" rows={rows} rowKey={(r: any) => r.id} findText={(r: any) => `${r.what} ${r.by} ${r.area}`} findLabel="Find a change, person or part"
          noun={["change", "changes"]} empty="No changes yet."
          tools={<Segmented label="Where" small value={sys} onChange={setSys} options={[["all", "Everywhere"], ["canvas", "Canvas"], ["blackbaud", "Blackbaud"]]} />}
          columns={[
            { key: "at", label: "When", sort: (r: any) => r.at, render: (r: any) => <span className="u-small">{when(r.at)}</span> },
            { key: "what", label: "What", rowHeader: true, render: (r: any) => <><Hl>{r.what}</Hl> {r.system === "blackbaud" ? <Tag tone="ink">Blackbaud</Tag> : null}</> },
            { key: "by", label: "Who", sort: (r: any) => r.by, render: (r: any) => <Hl>{r.by}</Hl> },
            { key: "area", label: "From", sort: (r: any) => r.area, render: (r: any) => r.href ? <AppLink href={r.href}>{r.area}</AppLink> : <span className="u-small">{r.area}</span> },
          ]} />
      </Sheet>
      {q.data.total > q.data.changes.length ? <p className="u-fine">The latest {q.data.changes.length} of {q.data.total} changes.</p> : null}
    </>
  );
}
