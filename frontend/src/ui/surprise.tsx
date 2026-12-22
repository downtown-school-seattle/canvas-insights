// A line shown the first time something is finished (then the plain one, or nothing).

import { useState, type ReactNode } from "react";
import { firstTime, surprisesOn } from "../lib/surprise";

export function OnceLine({ id, text, plain = null }: { id: string; text: ReactNode; plain?: ReactNode }) {
  const [show] = useState(() => surprisesOn() && firstTime(id));
  return <>{show ? text : plain}</>;
}
