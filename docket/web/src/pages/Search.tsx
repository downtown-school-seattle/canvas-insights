import { SearchIcon } from "lucide-react";
import { useState } from "react";
import { useData } from "@/data";
import { Link, navigate, usePlace } from "@/router";
import type { Project, Task } from "@/types";
import { Empty, PageHeader, Problem, ProjectIcon, Spinner } from "@/components/common";
import { Input } from "@/components/ui/basics";
import { TaskTable } from "@/features/TaskTable";

export function SearchPage() {
  const place = usePlace();
  const q = place.query.get("q") || "";
  const [draft, setDraft] = useState(q);
  const { data, error, reload } = useData<{ tasks: Task[]; projects: Project[] }>(q ? "/search?q=" + encodeURIComponent(q) : null);
  return (
    <div className="flex min-h-full flex-col">
      <PageHeader title={q ? `Results for “${q}”` : "Search"}>
        <form role="search" className="relative mt-3 mb-4 max-w-xl" onSubmit={(e) => { e.preventDefault(); navigate("/search?q=" + encodeURIComponent(draft.trim()), { replace: true }); }}>
          <SearchIcon className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Search tasks and projects" aria-label="Search tasks and projects" className="h-9 pl-8" autoFocus />
        </form>
      </PageHeader>
      <div className="flex flex-col gap-6 px-4 py-4 md:px-6">
        {!q ? null : error ? <Problem error={error} retry={reload} /> : !data ? <Spinner /> : !data.tasks.length && !data.projects.length ? (
          <Empty title="Nothing found" icon={<SearchIcon className="size-5" />}>Try fewer words, or a task's key like SYS-12.</Empty>
        ) : (
          <>
            {data.projects.length > 0 && (
              <section className="flex flex-col gap-2">
                <h2 className="text-[13px] font-medium text-muted-foreground">Projects</h2>
                <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                  {data.projects.map((p) => (
                    <Link key={p.key} to={"/p/" + p.key} className="flex items-center gap-3 rounded-lg border bg-card p-3 text-foreground hover:bg-muted/50 hover:no-underline">
                      <ProjectIcon code={p.key} size="md" /><span className="min-w-0"><span className="block truncate text-[13px] font-medium">{p.name}</span><span className="block text-xs text-muted-foreground">{p.team?.name}</span></span>
                    </Link>
                  ))}
                </div>
              </section>
            )}
            {data.tasks.length > 0 && <TaskTable groups={[{ id: "results", title: "Tasks", tasks: data.tasks, change: null }]} columns={["assignee", "due", "project"]} showKey />}
          </>
        )}
      </div>
    </div>
  );
}
