// A titled part of a long setup form: its fields in columns that start level with each other, so a hint
// under one field doesn't push its neighbours out of line. Wrap a field in <Full> to give it the whole row.

import type { ReactNode } from "react";

export function FieldGroup({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="u-fgroup">
      <h3 className="u-fgroup-h">{title}</h3>
      <div className="u-fgroup-grid">{children}</div>
    </section>
  );
}

export function Full({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={className ? `u-fgroup-full ${className}` : "u-fgroup-full"}>{children}</div>;
}
