// shadcn's calendar, on react-day-picker 10.
import { ChevronLeftIcon, ChevronRightIcon } from "lucide-react";
import * as React from "react";
import { DayPicker, getDefaultClassNames } from "react-day-picker";
import { cn } from "@/lib/utils";
import { buttonVariants } from "./button";

export function Calendar({ className, classNames, showOutsideDays = true, ...props }: React.ComponentProps<typeof DayPicker>) {
  const d = getDefaultClassNames();
  return (
    <DayPicker showOutsideDays={showOutsideDays} weekStartsOn={1}
      className={cn("bg-transparent p-1 [--cell-size:--spacing(8)]", className)}
      classNames={{
        root: cn("w-fit", d.root),
        months: cn("relative flex flex-col gap-4", d.months),
        month: cn("flex w-full flex-col gap-3", d.month),
        nav: cn("absolute inset-x-0 top-0 flex w-full items-center justify-between gap-1", d.nav),
        button_previous: cn(buttonVariants({ variant: "ghost", size: "icon-sm" }), "aria-disabled:opacity-50", d.button_previous),
        button_next: cn(buttonVariants({ variant: "ghost", size: "icon-sm" }), "aria-disabled:opacity-50", d.button_next),
        month_caption: cn("flex h-7 w-full items-center justify-center px-8", d.month_caption),
        caption_label: cn("text-sm font-medium select-none", d.caption_label),
        month_grid: cn("w-full border-collapse", d.month_grid),
        weekdays: cn("flex", d.weekdays),
        weekday: cn("flex-1 rounded-md text-[0.75rem] font-normal text-muted-foreground select-none", d.weekday),
        week: cn("mt-1 flex w-full", d.week),
        day: cn("group/day relative aspect-square h-full w-full p-0 text-center select-none", d.day),
        today: d.today,
        outside: cn("text-muted-foreground/60", d.outside),
        disabled: cn("text-muted-foreground opacity-50", d.disabled),
        hidden: cn("invisible", d.hidden),
        ...classNames,
      }}
      components={{
        Chevron: ({ orientation, className: c }) => orientation === "left"
          ? <ChevronLeftIcon className={cn("size-4", c)} /> : <ChevronRightIcon className={cn("size-4", c)} />,
        DayButton: ({ modifiers, className: c, ...p }) => (
          <button {...p} className={cn(
            "flex size-(--cell-size) items-center justify-center rounded-md text-[13px] font-normal hover:bg-muted focus-visible:ring-[3px] focus-visible:ring-ring/40 focus-visible:outline-none",
            // Today stands out, unless it's the chosen day: then it's white on the colour like any chosen day.
            modifiers.today && !modifiers.selected && "font-semibold text-primary",
            modifiers.selected && "bg-primary text-primary-foreground hover:bg-primary/90", c)} />
        ),
      }}
      {...props} />
  );
}
