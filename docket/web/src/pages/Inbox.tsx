// Inbox: assignments, mentions and changes on tasks you follow.
import { AtSignIcon, CheckCheckIcon, CheckCircle2Icon, ClipboardListIcon, StampIcon, MessageSquareIcon, UserPlusIcon, BellIcon } from "lucide-react";
import { useState } from "react";
import { post } from "@/api";
import { mutate, refresh, useData } from "@/data";
import { ago, exact } from "@/dates";
import { cn } from "@/lib/utils";
import { navigate, openTask } from "@/router";
import { AllDone, PageHeader, Problem, Spinner } from "@/components/common";
import { attempt } from "@/components/toast";
import { Button } from "@/components/ui/button";

interface Item { id: string; text: string; task_key: string; at: string; read: boolean; kind: string }
const ICON: Record<string, React.ReactNode> = {
  assigned: <UserPlusIcon className="size-4 text-primary" />, mentioned: <AtSignIcon className="size-4 text-chart-5" />,
  comment: <MessageSquareIcon className="size-4 text-muted-foreground" />, done: <CheckCircle2Icon className="size-4 text-success" />,
  request: <ClipboardListIcon className="size-4 text-primary" />, approval: <StampIcon className="size-4 text-warning" />,
};

export function Inbox() {
  const { data, error, reload } = useData<{ items: Item[] }>("/inbox");
  const [filter, setFilter] = useState<"all" | "unread">("all");
  const items = (data?.items || []).filter((i) => filter === "all" || !i.read);
  const unread = (data?.items || []).filter((i) => !i.read).length;
  const open = (i: Item) => {
    if (!i.read) {
      mutate<{ items: Item[] }>("/inbox", (d) => ({ ...d, items: d.items.map((x) => (x.id === i.id ? { ...x, read: true } : x)) }));
      void post(`/inbox/${i.id}/read`).then(() => refresh("/me"));
    }
    if (i.kind === "request" || i.kind === "approval") navigate("/requests" + (i.kind === "approval" ? "?tab=approve" : "?tab=mine"));
    else openTask(i.task_key);
  };
  return (
    <div className="flex min-h-full flex-col">
      <PageHeader title="Inbox" subtitle="Assignments, mentions, requests, approvals, and changes on tasks you follow."
        actions={unread > 0 && <Button variant="outline" size="sm" onClick={() => void attempt(async () => { await post("/inbox/read"); refresh(); })}><CheckCheckIcon />Mark all read</Button>}>
        <div className="mt-3 -mb-px flex gap-1">
          {([["all", "Activity"], ["unread", `Unread${unread ? ` (${unread})` : ""}`]] as const).map(([k, l]) => (
            <button key={k} type="button" aria-pressed={filter === k} onClick={() => setFilter(k)}
              className={cn("h-9 border-b-2 border-transparent px-2.5 text-[13px] font-medium text-muted-foreground hover:text-foreground", filter === k && "border-primary text-foreground")}>{l}</button>
          ))}
        </div>
      </PageHeader>
      <div className="w-full max-w-3xl px-4 py-4 md:px-6">
        {error ? <Problem error={error} retry={reload} /> : !data ? <Spinner /> : !items.length ? (
          <AllDone title={filter === "unread" ? "No unread notifications" : "You're all caught up"}>When someone assigns you a task or mentions you, it shows up here.</AllDone>
        ) : (
          <ul className="overflow-hidden rounded-xl border bg-card">
            {items.map((i) => (
              <li key={i.id}>
                <button type="button" onClick={() => open(i)}
                  className={cn("flex w-full items-start gap-3 border-b px-4 py-3 text-left last:border-0 hover:bg-muted/50", !i.read && "bg-accent/30")}>
                  <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-muted">{ICON[i.kind] || <BellIcon className="size-4 text-muted-foreground" />}</span>
                  <span className="min-w-0 flex-1">
                    <span className={cn("block text-[13.5px]", !i.read && "font-semibold")}>{i.text}</span>
                    <span className="mt-0.5 block text-xs text-muted-foreground"><span className="font-mono">{i.task_key}</span> · <time dateTime={i.at} title={exact(i.at)}>{ago(i.at)}</time></span>
                  </span>
                  {!i.read && <span className="mt-2 size-2 shrink-0 rounded-full bg-primary" aria-label="Unread" />}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
