// The whole app: the frame (sidebar, top bar), which screen each address shows, and the
// task pane that slides over whatever you were looking at.
import { useEffect, useState } from "react";
import { type ApiError, onApiProblem } from "./api";
import { useData } from "./data";
import { cn } from "./lib/utils";
import { navigate, usePlace } from "./router";
import type { Me } from "./types";
import { useTheme } from "./app/theme";
import { Sidebar } from "./app/Sidebar";
import { TopBar } from "./app/TopBar";
import { Palette } from "./app/Palette";
import { Shortcuts } from "./app/Shortcuts";
import { CreateTask } from "./app/CreateTask";
import { Problem, Spinner } from "./components/common";
import { ConfirmHost, Toaster } from "./components/toast";
import { Button } from "./components/ui/button";
import { TooltipProvider } from "./components/ui/menus";
import { TaskPane } from "./pages/TaskPane";
import { Home } from "./pages/Home";
import { MyTasks } from "./pages/MyTasks";
import { Inbox } from "./pages/Inbox";
import { Requests } from "./pages/Requests";
import { MeetingNotes } from "./pages/MeetingNotes";
import { SearchPage } from "./pages/Search";
import { ProjectPage } from "./pages/Project";
import { ProjectSettings } from "./pages/ProjectSettings";
import { NewProject } from "./pages/NewProject";
import { TeamPage } from "./pages/Team";
import { GoalPage, Goals } from "./pages/Goals";
import { Workload } from "./pages/Workload";
import { SettingsPage } from "./pages/Settings";
import { JiraImport } from "./pages/JiraImport";
import { StartTemplate, Templates } from "./pages/Templates";
import { AdminPeople, AdminTeams } from "./pages/Admin";

function Screen({ path }: { path: string }) {
  let m: RegExpMatchArray | null;
  if (path === "/" || path === "") return <Home />;
  if (path === "/my-tasks") return <MyTasks />;
  if (path === "/inbox") return <Inbox />;
  if (path === "/ask" || path === "/requests") return <Requests />;  // /requests: links in older notices
  if (path === "/notes") return <MeetingNotes />;
  if (path === "/search") return <SearchPage />;
  if (path === "/goals") return <Goals />;
  if ((m = path.match(/^\/goals\/([^/]+)$/))) return <GoalPage id={decodeURIComponent(m[1])} />;
  if (path === "/people") return <Workload />;
  if (path === "/settings" || path.startsWith("/settings/")) return <SettingsPage />;
  if (path === "/import/jira") return <JiraImport />;
  if (path === "/templates") return <Templates />;
  if ((m = path.match(/^\/templates\/([^/]+)$/))) return <StartTemplate key={m[1]} id={decodeURIComponent(m[1])} />;
  if (path === "/admin") return <AdminTeams />;
  if (path === "/admin/people") return <AdminPeople />;
  if (path === "/projects/new") return <NewProject />;
  if ((m = path.match(/^\/teams\/([^/]+)$/))) return <TeamPage id={decodeURIComponent(m[1])} />;
  if ((m = path.match(/^\/p\/([A-Z0-9]+)\/access$/))) return <ProjectSettings projectKey={m[1]} />;
  if ((m = path.match(/^\/p\/([A-Z0-9]+)$/))) return <ProjectPage projectKey={m[1]} />;
  return <Problem error={{ message: "There's no page at this address.", status: 404 }} />;
}

/** What shows behind a task pane opened straight from a link: its project, or My tasks. */
function behind(key: string, own: string) {
  const project = key.split("-")[0];
  return project === own ? "/my-tasks" : "/p/" + project;
}

export function App() {
  const { data: me, error } = useData<Me>("/me");
  const place = usePlace();
  const [blocked, setBlocked] = useState<ApiError | null>(null);
  const [drawer, setDrawer] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [palette, setPalette] = useState(false);
  const [help, setHelp] = useState(false);
  const [creating, setCreating] = useState(false);
  useTheme(me?.theme);

  useEffect(() => onApiProblem((e) => setBlocked(e)), []);
  useEffect(() => setDrawer(false), [place.path]);

  // Keyboard shortcuts, as in Asana. Not while typing.
  useEffect(() => {
    let lead = "";
    let timer = 0;
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette(true); return; }
      const t = e.target as HTMLElement;
      if (e.metaKey || e.ctrlKey || e.altKey || t.closest("input, textarea, select, [contenteditable], dialog, [role=menu], [role=dialog]")) return;
      const k = e.key.toLowerCase();
      if (lead === "tab" && k === "q") { e.preventDefault(); lead = ""; setCreating(true); return; }
      if (lead === "g") {
        lead = "";
        const to = { h: "/", m: "/my-tasks", i: "/inbox", g: "/goals", s: "/settings" }[k];
        if (to) { e.preventDefault(); navigate(to); }
        return;
      }
      if (e.key === "Tab" && !e.shiftKey) { lead = "tab"; window.clearTimeout(timer); timer = window.setTimeout(() => (lead = ""), 800); return; }
      if (k === "/") { e.preventDefault(); setPalette(true); }
      else if (e.key === "?") { e.preventDefault(); setHelp(true); }
      else if (k === "n") {
        const add = document.querySelector<HTMLElement>("[data-quick-add]");
        if (add) { e.preventDefault(); add.focus(); }
      } else if (k === "g") { lead = "g"; window.clearTimeout(timer); timer = window.setTimeout(() => (lead = ""), 1200); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (blocked && blocked.code !== "signed_out") return <Blocked message={blocked.message} />;
  if (blocked?.code === "signed_out") {
    return <div className="grid min-h-dvh place-items-center p-6"><Problem error={{ message: blocked.message }} /></div>;
  }
  if (!me) return <div className="grid min-h-dvh place-items-center">{error ? <Problem error={error} retry={() => location.reload()} /> : <Spinner />}</div>;

  const taskKey = place.path.match(/^\/t\/([A-Z][A-Z0-9]{1,5}-\d+)$/)?.[1] || null;
  const backgroundPath = taskKey ? (place.background || behind(taskKey, me.own_key)).split("?")[0] : place.path;

  return (
    <TooltipProvider>
      <div className="brand-strip flex h-dvh flex-col overflow-hidden pt-[5px] dark:pt-0">
        <a href="#main" className="sr-only z-50 rounded-md bg-background px-3 py-2 focus:not-sr-only focus:fixed focus:top-2 focus:left-2">Skip to content</a>
        <div className="flex min-h-0 flex-1">
          <Sidebar me={me} path={backgroundPath} className={cn("max-md:hidden", collapsed && "md:hidden")} />
          {drawer && (
            <div className="fixed inset-0 z-50 md:hidden">
              <div className="absolute inset-0 bg-black/50" onClick={() => setDrawer(false)} aria-hidden="true" />
              <Sidebar me={me} path={backgroundPath} onClose={() => setDrawer(false)} className="relative w-[min(18rem,85vw)] shadow-2xl animate-in" />
            </div>
          )}
          <div className="relative flex min-w-0 flex-1 flex-col" inert={drawer || undefined}>
            <TopBar me={me} onMenu={() => setDrawer(true)} onToggleSidebar={() => setCollapsed((c) => !c)}
              onSearch={() => setPalette(true)} onHelp={() => setHelp(true)} onCreateTask={() => setCreating(true)} />
            <main id="main" tabIndex={-1} className="min-h-0 flex-1 overflow-y-auto outline-none">
              <Screen key={backgroundPath} path={backgroundPath} />
            </main>
            {taskKey && <TaskPane key={taskKey} taskKey={taskKey} onClose={() => navigate(place.background || behind(taskKey, me.own_key))} />}
          </div>
        </div>
        <Palette open={palette} onClose={() => setPalette(false)} />
        <Shortcuts open={help} onClose={() => setHelp(false)} />
        <CreateTask open={creating} onClose={() => setCreating(false)} />
        <ConfirmHost />
        <Toaster />
      </div>
    </TooltipProvider>
  );
}

function Blocked({ message }: { message: string }) {
  return (
    <div className="grid min-h-dvh place-items-center bg-muted/40 p-6">
      <div className="flex max-w-sm flex-col items-center gap-3 rounded-2xl border bg-background p-8 text-center shadow-sm">
        <h1 className="text-lg font-semibold">Docket isn't open to you right now</h1>
        <p className="text-sm text-muted-foreground">{message}</p>
        <Button onClick={() => location.reload()}>Reload</Button>
      </div>
    </div>
  );
}
