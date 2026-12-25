// The school's dates (breaks, exam weeks, events), marked by an Insights admin on the year
// ribbon. Shown on the calendar, the timeline and the date picker, so nobody plans into a break.
import type { SchoolDate } from "./types";

export const on = (dates: SchoolDate[], day: string) => dates.filter((d) => d.start <= day && day <= d.end);
export const isBreak = (dates: SchoolDate[], day: string) => dates.some((d) => d.kind === "break" && d.start <= day && day <= d.end);
export const within = (dates: SchoolDate[], first: string, last: string) => dates.filter((d) => d.start <= last && d.end >= first);
