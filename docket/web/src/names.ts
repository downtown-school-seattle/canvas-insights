// Names and initials for email addresses, gathered from every API answer.
import { useSyncExternalStore } from "react";
import type { Names, Person } from "./types";

let names: Names = {};
const subs = new Set<() => void>();

export function addNames(more: Names) {
  let changed = false;
  for (const [k, v] of Object.entries(more)) {
    const old = names[k];
    if (!old || old.name !== v.name) {
      changed = true;
      break;
    }
  }
  if (!changed) return;
  names = { ...names, ...more };
  subs.forEach((fn) => fn());
}

function fallback(address: string): Person {
  const local = address.split("@")[0] || address;
  const name = local.replace(/[._-]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  const parts = name.split(" ").filter(Boolean);
  const initials = ((parts[0]?.[0] || "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase() || "?";
  let h = 0;
  for (const ch of address) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return { name, initials, color: h % 8 };
}

export function person(address: string): Person {
  return names[address] || fallback(address);
}

export function useNames(): (address: string) => Person {
  useSyncExternalStore(
    (fn) => {
      subs.add(fn);
      return () => subs.delete(fn);
    },
    () => names,
  );
  return person;
}
