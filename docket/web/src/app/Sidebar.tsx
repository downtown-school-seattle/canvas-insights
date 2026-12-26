// The sidebar, laid out as in Asana, in Insights' colours and with the school's logo: where you are, your projects by team, and admin.
import {
  ArrowLeftIcon, BarChart3Icon, ChevronDownIcon, CircleCheckIcon, ClipboardListIcon, HomeIcon, InboxIcon, LockIcon, PlusIcon, SettingsIcon, ShieldIcon,
  TargetIcon, UsersIcon, XIcon,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import { Link } from "@/router";
import type { Me } from "@/types";
import { ProjectIcon } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/menus";

function Item({ to, icon, label, current, extra, small, dot }: {
  to: string; icon: ReactNode; label: string; current: boolean; extra?: ReactNode; small?: boolean;
  /** A dot on the icon, for when the sidebar is a narrow rail and the count beside it is out of sight. */
  dot?: boolean;
}) {
  return (
    <Link to={to} aria-current={current ? "page" : undefined} className={cn(
      "group flex h-8 items-center gap-2.5 rounded-md px-2 text-[13.5px] text-sidebar-foreground/85 hover:bg-sidebar-accent hover:text-sidebar-foreground hover:no-underline",
      current && "bg-sidebar-accent font-medium text-sidebar-foreground", small && "h-7 text-[13px]")}>
      <span className="relative flex size-4 shrink-0 items-center justify-center text-sidebar-muted group-aria-[current=page]:text-sidebar-foreground [&_svg]:size-4">
        {icon}{dot && <span className="rail-dot absolute -top-1 -right-1 size-2 rounded-full bg-sidebar-primary ring-2 ring-sidebar" aria-hidden="true" />}
      </span>
      <span className="min-w-0 flex-1 truncate">{label}</span>
      {extra}
    </Link>
  );
}

function Group({ title, children, action, defaultOpen = true }: { title: string; children: ReactNode; action?: ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <Collapsible open={open} onOpenChange={setOpen} className="flex flex-col gap-px">
      <div className="group/g flex items-center pr-1">
        <CollapsibleTrigger className="rail-hide flex h-7 flex-1 items-center gap-1 rounded-md px-2 text-xs font-medium text-sidebar-muted hover:text-sidebar-foreground">
          {title}<ChevronDownIcon className={cn("size-3.5 transition-transform", !open && "-rotate-90")} />
        </CollapsibleTrigger>
        {action}
      </div>
      <CollapsibleContent className="flex flex-col gap-px">{children}</CollapsibleContent>
    </Collapsible>
  );
}

/**
 * The sidebar. With `rail`, it's the collapsed one: a narrow strip of icons, still clickable, that opens out
 * over the page while the pointer is on it or something in it has keyboard focus (styles/tailwind.css).
 */
export function Sidebar({ me, path, onClose, className, rail }: { me: Me; path: string; onClose?: () => void; className?: string; rail?: boolean }) {
  const live = me.projects.filter((p) => !p.archived);
  const teams = me.teams.filter((t) => t.member || live.some((p) => p.team?.id === t.id));
  const canCreate = me.teams.some((t) => t.can_create);
  return (
    <nav aria-label="Docket" className={cn("flex h-full w-60 shrink-0 flex-col border-r border-sidebar-border bg-sidebar text-sidebar-foreground",
      rail && "docket-rail absolute inset-y-0 left-0 z-30 w-12 overflow-hidden", className)}>
      <div className={cn("flex h-12 items-center gap-2 px-3", rail && "px-2")}>
        <Link to="/" className="flex min-w-0 flex-1 items-center gap-2 rounded-md px-1 py-1 hover:no-underline">
          {/* The school's logo, a thin rule, then Docket: as in Insights' menu bar. A wide wordmark keeps a
              readable height; its white background melts into the sidebar (dark mode: a small white card).
              The rail has room for a square only, so it shows Docket's mark and no logo. */}
          {me.logo && !rail ? <img src={me.logo} alt="" className="h-7 max-w-[128px] shrink-0 object-contain mix-blend-multiply dark:rounded-sm dark:bg-white dark:px-1 dark:py-0.5 dark:mix-blend-normal" />
            : <span className="flex size-6 shrink-0 items-center justify-center rounded-md bg-primary text-primary-foreground"><CircleCheckIcon className="size-4" /></span>}
          <span className={cn("truncate font-serif text-[17px] font-semibold tracking-tight", me.logo && !rail && "border-l border-sidebar-border pl-2.5 leading-[22px]", rail && "rail-hide")}>{me.title}</span>
        </Link>
        {onClose && <Button variant="ghost" size="icon-sm" className="text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-foreground" aria-label="Close menu" onClick={onClose}><XIcon /></Button>}
      </div>
      <div className="flex flex-1 flex-col gap-4 overflow-y-auto px-2 pb-3">
        <div className="flex flex-col gap-px">
          <Item to="/" icon={<HomeIcon />} label="Home" current={path === "/"} />
          <Item to="/my-tasks" icon={<CircleCheckIcon />} label="My tasks" current={path === "/my-tasks"} />
          <Item to="/inbox" icon={<InboxIcon />} label="Inbox" current={path === "/inbox"} dot={rail && !!me.unread}
            extra={me.unread ? <span className="rounded-full bg-sidebar-primary px-1.5 text-[11px] font-semibold text-sidebar tabular-nums" aria-label={`${me.unread} unread`}>{me.unread}</span> : null} />
          {!me.guest && <Item to="/ask" icon={<ClipboardListIcon />} label="Ask a team" current={path === "/ask" || path === "/requests"} dot={rail && !!me.to_approve}
            extra={me.to_approve ? <span className="rounded-full bg-sidebar-primary px-1.5 text-[11px] font-semibold text-sidebar tabular-nums" aria-label={`${me.to_approve} to approve`}>{me.to_approve}</span> : null} />}
        </div>
        {!me.guest && (
          <Group title="Overview">
            <Item to="/goals" icon={<TargetIcon />} label="Goals" current={path.startsWith("/goals")} />
            <Item to="/people" icon={<BarChart3Icon />} label="Workload" current={path === "/people"} />
          </Group>
        )}
        <Group title={me.guest ? "Shared with you" : "Projects"} action={canCreate ? (
          <Link to="/projects/new" aria-label="New project" className="flex size-6 items-center justify-center rounded-md text-sidebar-muted hover:bg-sidebar-accent hover:text-sidebar-foreground"><PlusIcon className="size-4" /></Link>
        ) : undefined}>
          {live.map((p) => (
            <Item key={p.key} to={"/p/" + p.key} icon={<ProjectIcon code={p.key} size="xs" />} label={p.name} small current={path.startsWith("/p/" + p.key)}
              extra={p.visibility === "private" ? <LockIcon className="size-3 text-sidebar-muted" aria-label="Private" /> : null} />
          ))}
          {!live.length && <p className="rail-hide px-2 py-1 text-xs whitespace-nowrap text-sidebar-muted">No projects yet.</p>}
        </Group>
        {teams.length > 0 && (
          <Group title="Teams">
            {teams.map((t) => <Item key={t.id} to={"/teams/" + t.id} icon={<UsersIcon />} label={t.name} small current={path === "/teams/" + t.id} />)}
          </Group>
        )}
        {me.admin && (
          <Group title="Admin" defaultOpen={path.startsWith("/admin")}>
            <Item to="/admin/people" icon={<ShieldIcon />} label="People on Docket" small current={path === "/admin/people"} />
            <Item to="/admin" icon={<UsersIcon />} label="Teams" small current={path === "/admin"} />
          </Group>
        )}
      </div>
      <div className="border-t border-sidebar-border p-2">
        <Item to="/settings" icon={<SettingsIcon />} label="Settings" current={path.startsWith("/settings")} />
        <a href="/home" className="flex h-8 items-center gap-2.5 rounded-md px-2 text-[13.5px] whitespace-nowrap text-sidebar-foreground/85 hover:bg-sidebar-accent hover:text-sidebar-foreground hover:no-underline">
          <ArrowLeftIcon className="size-4 shrink-0 text-sidebar-muted" /><span className="min-w-0 flex-1 truncate">Go to {me.insights}</span>
        </a>
      </div>
    </nav>
  );
}
