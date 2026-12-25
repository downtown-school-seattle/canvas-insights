// How serious each support flag is. Urgent flags (a grade below the line, nothing turned in lately)
// are red; the rest are amber, "keep an eye on". A flagged row gets one coloured edge for its most
// serious flag, and the flags themselves say why, each with its own sign as well as its colour.
export const URGENT_FLAGS = new Set(["low_grade", "low_summative", "inactive"]);

export type FlagLevel = "urgent" | "watch";

export const flagLevel = (key: string): FlagLevel => (URGENT_FLAGS.has(key) ? "urgent" : "watch");

/** The most serious level among some flags, or null when there are none. */
export function worst(flags: { key: string }[]): FlagLevel | null {
  if (!flags.length) return null;
  return flags.some((f) => URGENT_FLAGS.has(f.key)) ? "urgent" : "watch";
}

/** The row edge for a list of students. */
export const flagEdge = (flags: { key: string }[]) => {
  const w = worst(flags);
  return w === "urgent" ? "u-edge-red" : w === "watch" ? "u-edge-amber" : undefined;
};

/** Lists of students fall into three groups, most serious first. */
export const FLAG_GROUPS = ["Needs attention", "Keep an eye on", "No flags"];
export const flagGroup = (flags: { key: string }[]) => {
  const w = worst(flags);
  return w === "urgent" ? FLAG_GROUPS[0] : w === "watch" ? FLAG_GROUPS[1] : FLAG_GROUPS[2];
};
