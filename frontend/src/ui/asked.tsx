// "Asked of you" first: what this person is asked to do, apart from the
// full record below (as common.js asked() and fullHeading() on the classic
// pages; the styles are app.css's .asked and .full-h).

import type { ReactNode } from "react";

export type AskedItem = { title?: ReactNode; sub?: ReactNode; body?: ReactNode; node?: ReactNode; done?: boolean; key?: string };

export function Asked({ title = "Asked of you", lede, items, none = "Nothing is asked of you here right now." }: {
  title?: string; lede?: ReactNode; items: AskedItem[]; none?: ReactNode;
}) {
  const open = items.filter((x) => !x.done).length;
  return (
    <section className={"asked" + (open ? "" : " all-done")} aria-label={title}>
      <h2 className="asked-h">{open ? `${title} (${open})` : `${title}: all done`}</h2>
      {lede ? <p className="asked-lede">{lede}</p> : null}
      {items.length ? (
        <ol className="asked-list">
          {items.map((x, i) => x.node ? (
            <li key={x.key || i} className={"asked-node" + (x.done ? " is-done" : "")}>{x.node}</li>
          ) : (
            <li key={x.key || i} className={"asked-item" + (x.done ? " is-done" : "")}>
              <div className="asked-title">
                <span className="asked-mark" aria-hidden="true">{x.done ? "✓" : ""}</span>
                {/* One piece, so the comma sits against the title rather than across the flex gap. */}
                <span><strong>{x.title}</strong>{x.sub ? <span className="u-muted u-small">, {x.sub}</span> : null}</span>
                {x.done ? <span className="u-hide"> (done)</span> : null}
              </div>
              {x.body}
            </li>
          ))}
        </ol>
      ) : <p className="u-muted">{none}</p>}
    </section>
  );
}

export function FullHeading({ children, hint }: { children: ReactNode; hint?: ReactNode }) {
  return <div className="full-h"><h2>{children}</h2>{hint ? <p className="u-muted u-small">{hint}</p> : null}</div>;
}

/** A status with its own look and sign (app.css .state), never colour alone. */
export function State({ kind, children }: { kind: string; children: ReactNode }) {
  return <span className={`state state-${kind}`}>{children}</span>;
}
