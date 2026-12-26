// The pop-up pickers Asana uses everywhere: people, due dates, labels, and one-of choices.
import { CalendarIcon, CheckIcon, CircleAlertIcon, PlusIcon, UserIcon, XIcon } from "lucide-react";
import { lazy, Suspense, useState, type ReactNode } from "react";
import { addDays, iso, long, monthDay, parse, short } from "@/dates";
import { within } from "@/school";
import { cn } from "@/lib/utils";
import { useNames } from "@/names";
import { Avatar, LabelChip, Named, useMe } from "./common";
import { Button } from "./ui/button";
const Calendar = lazy(() => import("./ui/calendar").then((m) => ({ default: m.Calendar })));  // loads with the first date picker opened
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "./ui/command";
import { Popover, PopoverContent, PopoverTrigger } from "./ui/menus";

const EMAIL = /^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/;

/** Choose people by name or address; clicking toggles them. */
export function PeopleList({ people, chosen, onToggle, allowAny, placeholder = "Search people", single }: {
  people: string[]; chosen: string[]; onToggle: (email: string, on: boolean) => void; allowAny?: boolean; placeholder?: string; single?: boolean;
}) {
  const names = useNames();
  const [q, setQ] = useState("");
  const needle = q.trim().toLowerCase();
  const extra = allowAny && EMAIL.test(needle) && !people.includes(needle) ? needle : null;
  const sorted = [...people].sort((a, b) => Number(chosen.includes(b)) - Number(chosen.includes(a)) || names(a).name.localeCompare(names(b).name));
  return (
    <Command filter={(value, search) => (value.toLowerCase().includes(search.toLowerCase()) ? 1 : 0)}>
      <CommandInput value={q} onValueChange={setQ} placeholder={placeholder} autoFocus />
      <CommandList>
        <CommandEmpty>{allowAny ? "Type a full email address" : "Nobody matches"}</CommandEmpty>
        <CommandGroup>
          {sorted.map((e) => (
            <CommandItem key={e} value={`${names(e).name} ${e}`} onSelect={() => onToggle(e, single ? true : !chosen.includes(e))}>
              <Avatar email={e} size="xs" tip={false} />
              <span className="truncate">{names(e).name}</span>
              <span className="truncate text-xs text-muted-foreground">{e}</span>
              {chosen.includes(e) && <CheckIcon className="ml-auto text-primary" />}
            </CommandItem>
          ))}
          {extra && (
            <CommandItem value={extra} onSelect={() => onToggle(extra, true)}>
              <PlusIcon /> Add <b className="font-medium">{extra}</b>
            </CommandItem>
          )}
        </CommandGroup>
      </CommandList>
    </Command>
  );
}

/** A trigger showing who's assigned, opening a people picker. */
export function AssigneeField({ people, chosen, onChange, disabled, compact, className }: {
  people: string[]; chosen: string[]; onChange: (next: string[]) => void; disabled?: boolean; compact?: boolean; className?: string;
}) {
  const names = useNames();
  const [open, setOpen] = useState(false);
  const label = chosen.length ? chosen.map((e) => names(e).name).join(", ") : "No assignee";
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild disabled={disabled}>
        <button type="button" className={cn(
          "inline-flex h-7 max-w-full items-center gap-1.5 rounded-md px-1.5 text-[13px] hover:bg-muted disabled:pointer-events-none data-[state=open]:bg-muted", className)}>
          <Named name={`Assignee: ${label}`}>
          {chosen.length ? (
            <>
              <span className="flex -space-x-1.5">{chosen.slice(0, 3).map((e) => <Avatar key={e} email={e} size="xs" ring tip={false} />)}</span>
              {!compact && <span className="truncate">{chosen.length === 1 ? names(chosen[0]).name : `${chosen.length} people`}</span>}
            </>
          ) : (
            <span className="inline-flex items-center gap-1.5 text-muted-foreground">
              <span className="inline-flex size-5 items-center justify-center rounded-full border border-dashed border-muted-foreground/50"><UserIcon className="size-3" /></span>
              {!compact && "No assignee"}
            </span>
          )}
          </Named>
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-72 p-0">
        <PeopleList people={people} chosen={chosen} onToggle={(e, on) => onChange(on ? [...chosen, e] : chosen.filter((x) => x !== e))} />
      </PopoverContent>
    </Popover>
  );
}

function quick(today: string): [string, string][] {
  const dow = (parse(today)!.getDay() + 6) % 7;
  return [["Today", today], ["Tomorrow", addDays(today, 1)], ["This Friday", addDays(today, (4 - dow + 7) % 7)],
          ["Next Monday", addDays(today, 7 - dow)], ["In 2 weeks", addDays(today, 14)]];
}

/** A calendar with quick choices, for any date. */
export function DatePanel({ value, onChange, close, allowClear = true }: {
  value: string | null; onChange: (v: string | null) => void; close: () => void; allowClear?: boolean;
}) {
  const me = useMe();
  const pick = (v: string | null) => { onChange(v); close(); };
  const [month, setMonth] = useState<Date>(parse(value) ?? parse(me.today)!);
  const shown = within(me.school_dates, iso(new Date(month.getFullYear(), month.getMonth(), 1)), iso(new Date(month.getFullYear(), month.getMonth() + 1, 0)));
  const breaks = me.school_dates.filter((s) => s.kind === "break").map((s) => ({ from: parse(s.start)!, to: parse(s.end)! }));
  return (
    <div className="flex flex-col gap-2 sm:flex-row">
      <div className="flex flex-row flex-wrap gap-1 sm:w-40 sm:flex-col sm:border-r sm:pr-2">
        {quick(me.today).map(([label, v]) => (
          <Button key={label} variant="ghost" size="sm" className={cn("justify-between font-normal", value === v && "bg-accent text-accent-foreground")} onClick={() => pick(v)}>
            {label}<span className="text-xs text-muted-foreground">{monthDay(v)}</span>
          </Button>
        ))}
        {allowClear && value && <Button variant="ghost" size="sm" className="justify-start font-normal text-destructive" onClick={() => pick(null)}><XIcon /> No date</Button>}
      </div>
      <div>
        <Suspense fallback={<div className="h-72 w-64" aria-busy="true" />}>
          <Calendar mode="single" selected={parse(value) ?? undefined} month={month} onMonthChange={setMonth}
            modifiers={{ away: breaks }} modifiersClassNames={{ away: "bg-muted" }} onSelect={(d) => d && pick(iso(d))} today={parse(me.today)!} />
        </Suspense>
        {shown.length > 0 && <ul className="max-w-60 px-3 pb-1 text-xs text-muted-foreground">
          {shown.map((s) => <li key={s.name + s.start}>{s.name}, {s.start === s.end ? monthDay(s.start) : `${monthDay(s.start)} – ${monthDay(s.end)}`}</li>)}</ul>}
      </div>
    </div>
  );
}

export function DateField({ value, onChange, disabled, label = "Due date", placeholder = "No due date", children, className, done, plain }: {
  value: string | null; onChange: (v: string | null) => void; disabled?: boolean; label?: string; placeholder?: string;
  children?: ReactNode; className?: string; done?: boolean; /** A start date: never shown as late. */ plain?: boolean;
}) {
  const me = useMe();
  const [open, setOpen] = useState(false);
  if (plain) done = true;
  const late = !done && value && value < me.today;
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild disabled={disabled}>
        <button type="button" className={cn(
          "inline-flex h-7 items-center gap-1.5 rounded-md px-1.5 text-[13px] whitespace-nowrap hover:bg-muted disabled:pointer-events-none data-[state=open]:bg-muted",
          !value && "text-muted-foreground", late && "text-destructive", value === me.today && !done && "text-success", className)}>
          <Named name={`${label}: ${value ? long(value) + (late ? ", late" : "") : "none"}`}>
          {children ?? (
            <>
              {!value && <span className="inline-flex size-5 items-center justify-center rounded-full border border-dashed border-muted-foreground/50"><CalendarIcon className="size-3" /></span>}
              {late && <CircleAlertIcon className="size-3.5 shrink-0" />}{/* late: a sign as well as red */}
              {value ? short(value, me.today) : placeholder}
            </>
          )}
          </Named>
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-auto p-2" align="start">
        <DatePanel value={value} onChange={onChange} close={() => setOpen(false)} />
      </PopoverContent>
    </Popover>
  );
}

/** Labels: choose the project's, or make a new one by typing it. */
export function LabelList({ known, chosen, onChange }: { known: string[]; chosen: string[]; onChange: (labels: string[]) => void }) {
  const [q, setQ] = useState("");
  const needle = q.trim().toLowerCase().replace(/\s+/g, " ").slice(0, 24);
  const all = [...new Set([...chosen, ...known])];
  const toggle = (l: string) => onChange(chosen.includes(l) ? chosen.filter((x) => x !== l) : [...chosen, l]);
  return (
    <Command>
      <CommandInput value={q} onValueChange={setQ} placeholder="Find or make a label" autoFocus />
      <CommandList>
        <CommandEmpty>{needle ? null : "No labels yet"}</CommandEmpty>
        <CommandGroup>
          {all.map((l) => (
            <CommandItem key={l} value={l} onSelect={() => toggle(l)}>
              <LabelChip text={l} />{chosen.includes(l) && <CheckIcon className="ml-auto text-primary" />}
            </CommandItem>
          ))}
          {needle && !all.includes(needle) && (
            <CommandItem value={"make " + needle} onSelect={() => { onChange([...chosen, needle]); setQ(""); }}>
              <PlusIcon /> Make <LabelChip text={needle} />
            </CommandItem>
          )}
        </CommandGroup>
      </CommandList>
    </Command>
  );
}

/** Several choices from a list, ticked on and off, with a search box when the list is long. */
export function MultiList({ choices, chosen, onChange, placeholder, empty }: {
  choices: [string, string][]; chosen: string[]; onChange: (ids: string[]) => void; placeholder: string; empty: string;
}) {
  const toggle = (k: string) => onChange(chosen.includes(k) ? chosen.filter((x) => x !== k) : [...chosen, k]);
  return (
    <Command>
      {choices.length > 6 && <CommandInput placeholder={placeholder} autoFocus />}
      <CommandList>
        <CommandEmpty>{empty}</CommandEmpty>
        <CommandGroup>
          {choices.map(([k, l]) => (
            <CommandItem key={k} value={l + " " + k} onSelect={() => toggle(k)}>
              <span className="truncate">{l}</span>{chosen.includes(k) && <CheckIcon className="ml-auto shrink-0 text-primary" />}
            </CommandItem>
          ))}
        </CommandGroup>
      </CommandList>
    </Command>
  );
}

/** One choice from a short list, as a small menu. */
export function ChoiceList<T extends string>({ choices, value, onChange, render }: {
  choices: [T, string][]; value: T; onChange: (v: T) => void; render?: (v: T, label: string) => ReactNode;
}) {
  return (
    <Command>
      <CommandList>
        <CommandGroup>
          {choices.map(([k, l]) => (
            <CommandItem key={k} value={l} onSelect={() => onChange(k)}>
              {render ? render(k, l) : l}
              {k === value && <CheckIcon className="ml-auto text-primary" />}
            </CommandItem>
          ))}
        </CommandGroup>
      </CommandList>
    </Command>
  );
}

/** A field button that opens any of the lists above. */
export function FieldPopover({ trigger, children, disabled, label, width = "w-64", open: o, onOpenChange }: {
  trigger: ReactNode; children: (close: () => void) => ReactNode; disabled?: boolean; label: string; width?: string;
  open?: boolean; onOpenChange?: (o: boolean) => void;
}) {
  const [own, setOwn] = useState(false);
  const open = o ?? own;
  const set = onOpenChange ?? setOwn;
  return (
    <Popover open={open} onOpenChange={set}>
      <PopoverTrigger asChild disabled={disabled}>
        <button type="button" className="inline-flex h-7 max-w-full items-center gap-1.5 rounded-md px-1.5 text-[13px] hover:bg-muted disabled:pointer-events-none data-[state=open]:bg-muted">
          <Named name={label}>{trigger}</Named>
        </button>
      </PopoverTrigger>
      <PopoverContent className={cn("p-0", width)}>{children(() => set(false))}</PopoverContent>
    </Popover>
  );
}
