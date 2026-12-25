// Pieces many screens share: who's signed in, people, status and date chips, and the
// loading, empty and problem states.
import { AlertTriangleIcon, CircleAlertIcon, CircleCheckIcon, CircleDashedIcon, CircleIcon, ClockIcon, InboxIcon } from "lucide-react";
import type { ReactNode } from "react";
import { useData } from "@/data";
import { dueGroup, long, short, span } from "@/dates";
import { cn, hash } from "@/lib/utils";
import { useNames } from "@/names";
import type { Me, Status } from "@/types";
import { Badge } from "./ui/basics";
import { Button } from "./ui/button";
import { Tooltip } from "./ui/menus";

export function useMe(): Me {
  return useData<Me>("/me").data as Me; // screens only render once /me has loaded
}

// --- People ------------------------------------------------------------------------------

const SIZES = { xs: "size-5 text-[9px]", sm: "size-6 text-[10px]", md: "size-7 text-[11px]", lg: "size-9 text-sm", xl: "size-14 text-lg" };

export function Avatar({ email, size = "sm", className, ring, tip = true }: {
  email: string; size?: keyof typeof SIZES; className?: string; ring?: boolean; tip?: boolean;
}) {
  const p = useNames()(email);
  const el = (
    <span aria-hidden={!tip || undefined} className={cn(
      `tone-${p.color} inline-flex shrink-0 items-center justify-center rounded-full bg-(--tone) font-semibold tracking-wide text-white select-none dark:text-neutral-900`,
      SIZES[size], ring && "ring-2 ring-background", className)}>{p.initials}</span>
  );
  return tip ? <Tooltip content={`${p.name} · ${email}`}>{el}</Tooltip> : el;
}

export function AvatarStack({ emails, max = 3, size = "sm" }: { emails: string[]; max?: number; size?: keyof typeof SIZES }) {
  const names = useNames();
  if (!emails.length) return null;
  const label = emails.map((e) => names(e).name).join(", ");
  return (
    <Tooltip content={label}>
      <span className={cn("flex items-center", size === "md" || size === "lg" ? "-space-x-1" : "-space-x-1.5")} role="img" aria-label={label}>
        {emails.slice(0, max).map((e) => <Avatar key={e} email={e} size={size} ring tip={false} />)}
        {emails.length > max && <span className={cn("inline-flex items-center justify-center rounded-full bg-muted font-medium text-muted-foreground ring-2 ring-background", SIZES[size])}>+{emails.length - max}</span>}
      </span>
    </Tooltip>
  );
}

/** A control's full name for screen readers, with what's drawn hidden from them. Used instead of aria-label
 *  where the drawing holds text (initials, a short date), so the spoken name always contains the words people see. */
export function Named({ name, children }: { name: string; children: ReactNode }) {
  return <><span className="sr-only">{name}</span><span aria-hidden="true" className="contents">{children}</span></>;
}

export function Name({ email }: { email: string }) {
  return <>{useNames()(email).name}</>;
}

/** A project's coloured square, Asana style. */
export function ProjectIcon({ code, size = "sm", className }: { code: string; size?: "xs" | "sm" | "md" | "lg"; className?: string }) {
  const s = { xs: "size-2.5 rounded-[3px]", sm: "size-5 rounded-md text-[9px]", md: "size-8 rounded-lg text-xs", lg: "size-11 rounded-xl text-sm" }[size];
  return (
    <span aria-hidden="true" className={cn(`tone-${hash(code) % 8} inline-flex shrink-0 items-center justify-center bg-(--tone) font-bold text-white dark:text-neutral-900`, s, className)}>
      {size !== "xs" && code.slice(0, 2)}
    </span>
  );
}

// --- Status, priority, dates, labels --------------------------------------------------------

export const STATUS_LABEL: Record<Status, string> = { todo: "To do", doing: "In progress", waiting: "Waiting", done: "Done" };
const STATUS_STYLE: Record<Status, string> = {
  todo: "bg-muted text-muted-foreground", doing: "bg-accent text-accent-foreground",
  waiting: "bg-warning-soft text-warning", done: "bg-success-soft text-success",
};

// Each status has its own shape as well as its colour, so it reads without telling colours apart
// (amber and green, or red and amber, look alike to about 1 in 12 men): an empty ring for to do, a
// half-filled ring for in progress, a clock for waiting and a tick for done.
function StatusShape({ status, className }: { status: Status; className?: string }) {
  const c = cn("shrink-0", className);
  if (status === "done") return <CircleCheckIcon aria-hidden="true" className={cn(c, "text-success")} />;
  if (status === "waiting") return <ClockIcon aria-hidden="true" className={cn(c, "text-warning")} />;
  if (status === "doing") return <CircleDashedIcon aria-hidden="true" className={cn(c, "text-primary")} />;
  return <CircleIcon aria-hidden="true" className={cn(c, "text-muted-foreground")} />;
}

export function StatusBadge({ status, className }: { status: Status; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap", STATUS_STYLE[status], className)}>
      <StatusShape status={status} className="size-3" />{STATUS_LABEL[status]}
    </span>
  );
}
export function StatusDot({ status, className }: { status: Status; className?: string }) {
  return <StatusShape status={status} className={cn("size-3.5", className)} />;
}

export const PRIORITY_LABEL: Record<string, string> = { high: "High", normal: "Medium", low: "Low" };
export function PriorityBadge({ priority, quiet }: { priority: string; quiet?: boolean }) {
  if (quiet && priority === "normal") return null;
  const v = priority === "high" ? "danger" : priority === "low" ? "outline" : "accent";
  return <Badge variant={v as "danger"} className="rounded-full">{PRIORITY_LABEL[priority] || priority}</Badge>;
}

export function DueText({ due, start, done, className }: { due: string | null; start?: string | null; done?: boolean; className?: string }) {
  const me = useMe();
  if (!due) return null;
  const g = dueGroup(due, me.today);
  const text = start && start < due ? span(start, due, me.today) : short(due, me.today);
  return (
    <span title={"Due " + long(due)} className={cn("text-[13px] whitespace-nowrap text-muted-foreground",
      !done && g === "overdue" && "inline-flex items-center gap-1 font-medium text-destructive", !done && g === "today" && "font-medium text-success", className)}>
      {/* Late shows a sign as well as red, so it doesn't depend on telling red from green ("Today"). */}
      {!done && g === "overdue" && <CircleAlertIcon aria-hidden="true" className="size-3.5 shrink-0" />}{text}{!done && g === "overdue" && <span className="sr-only"> (late)</span>}
    </span>
  );
}

export function LabelChip({ text, className }: { text: string; className?: string }) {
  return (
    // The label's colour, darkened (lightened in dark mode) enough to read on its own tint: set as colours,
    // not a CSS filter, so the contrast is what it looks like and checkers can measure it.
    <span className={cn(`tone-${hash(text) % 8} inline-flex items-center rounded-full bg-(--tone)/15 px-2 py-px text-[11px] font-medium whitespace-nowrap dark:bg-(--tone)/20`,
      "text-[color-mix(in_oklch,var(--tone)_62%,black)] dark:text-[color-mix(in_oklch,var(--tone)_70%,white)]", className)}>
      {text}
    </span>
  );
}

// --- States -----------------------------------------------------------------------------------

export function Spinner({ className }: { className?: string }) {
  return (
    <div role="status" className={cn("flex justify-center py-16", className)}>
      <span className="size-6 animate-spin rounded-full border-2 border-muted border-t-primary" />
      <span className="sr-only">Loading…</span>
    </div>
  );
}

export function Empty({ title, children, icon, action, className }: {
  title: string; children?: ReactNode; icon?: ReactNode; action?: ReactNode; className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-2 px-6 py-14 text-center", className)}>
      <span className="mb-1 flex size-11 items-center justify-center rounded-full bg-muted text-muted-foreground">{icon ?? <InboxIcon className="size-5" />}</span>
      <h2 className="text-sm font-semibold">{title}</h2>
      {children && <p className="max-w-sm text-sm text-muted-foreground">{children}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function AllDone({ title, children }: { title: string; children?: ReactNode }) {
  return <Empty title={title} icon={<CircleCheckIcon className="size-5 text-success" />}>{children}</Empty>;
}

export function Problem({ error, retry }: { error: { message: string; status?: number }; retry?: () => void }) {
  const title = error.status === 404 ? "Not found" : error.status === 403 ? "You don't have access" : "That didn't load";
  return (
    <div role="alert" className="mx-auto my-12 flex max-w-md flex-col items-center gap-2 text-center">
      <span className="mb-1 flex size-11 items-center justify-center rounded-full bg-danger-soft text-destructive"><AlertTriangleIcon className="size-5" /></span>
      <h1 className="text-base font-semibold">{title}</h1>
      <p className="text-sm text-muted-foreground">{error.message}</p>
      {retry && <Button variant="outline" size="sm" className="mt-2" onClick={retry}>Try again</Button>}
    </div>
  );
}

/** The standard page frame: a header with title and actions, then the content. */
export function PageHeader({ title, icon, subtitle, actions, children, className }: {
  title: ReactNode; icon?: ReactNode; subtitle?: ReactNode; actions?: ReactNode; children?: ReactNode; className?: string;
}) {
  return (
    <header className={cn("border-b bg-background px-4 pt-4 md:px-6", !children && "pb-4", className)}>
      <div className="flex items-center gap-3">
        {icon}
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-lg font-semibold tracking-tight">{title}</h1>
          {subtitle && <div className="text-[13px] text-muted-foreground sm:truncate">{subtitle}</div>}
        </div>
        {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
      </div>
      {children}
    </header>
  );
}
