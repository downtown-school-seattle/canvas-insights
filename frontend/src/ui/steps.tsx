// Steps: a job done rarely, in order, where a mistake costs something (copying courses, changing class
// lists, deleting records), split into short pages. Each step has its own address, so Back, refresh and a
// copied link all land on it; the steps before it are listed and can be gone back to. The last step shows
// exactly what will happen and holds the one button that does it: nothing changes before then.

import { useEffect, useRef, type ReactNode } from "react";
import { useSearchParams } from "react-router";
import { Button, cx } from "./basics";

export type StepDef = {
  key: string;
  title: string;
  body: ReactNode;
  /** true when the next step can open; otherwise what's still needed, said under the Next button. */
  ready?: true | string;
  /** A step's own button, beside Next (which then steps aside to a plain button). */
  action?: ReactNode;
};

/** The step in the address, and a way to move to another (pushing it, so Back returns). */
export function useStep(id: string): [string, (key: string | null, replace?: boolean) => void] {
  const [params, setParams] = useSearchParams();
  const go = (key: string | null, replace = false) => setParams((p) => {
    const n = new URLSearchParams(p);
    if (key) n.set(`${id}.step`, key); else n.delete(`${id}.step`);
    return n;
  }, { replace });
  return [params.get(`${id}.step`) || "", go];
}

export function Steps({ id, label, steps, finish, leave }: {
  /** Names the steps in the address (?id.step=key). */
  id: string;
  /** What the steps are for, read by screen readers ("Copy courses"). */
  label: string;
  steps: StepDef[];
  /** The last step's buttons: the one that makes the change. */
  finish: ReactNode;
  /** A way out without doing it, back to the page the steps came from. */
  leave?: { text: string; onLeave: () => void };
}) {
  const [key, go] = useStep(id);
  // A step can't open before the ones it needs: a link to step three with step one undone opens step one.
  const asked = Math.max(0, steps.findIndex((s) => s.key === key));
  const blocked = steps.findIndex((s, i) => i < asked && s.ready !== undefined && s.ready !== true);
  const cur = blocked >= 0 ? blocked : asked;
  const step = steps[cur];
  const head = useRef<HTMLHeadingElement>(null);
  const first = useRef(true);
  useEffect(() => {
    // Moving between steps: the new step's heading takes focus, at the top of the screen.
    if (first.current) { first.current = false; return; }
    head.current?.focus({ preventScroll: true });
    head.current?.closest(".u-steps")?.scrollIntoView?.({ block: "start" });
  }, [cur]);
  const next = steps[cur + 1];
  const ready = step.ready === undefined || step.ready === true;
  return (
    <section className="u-steps" aria-label={label}>
      <ol className="u-steps-list">
        {steps.map((s, i) => (
          <li key={s.key} className={cx(i < cur && "done", i === cur && "now")} aria-current={i === cur ? "step" : undefined}>
            <span className="u-steps-n" aria-hidden="true">{i < cur ? "✓" : i + 1}</span>
            {i < cur ? <button type="button" onClick={() => go(s.key)}>{s.title}<span className="u-hide"> (done, go back to it)</span></button>
              : <span>{s.title}{i > cur ? <span className="u-hide"> (later)</span> : null}</span>}
          </li>
        ))}
      </ol>
      <div className="u-steps-body">
        <h2 className="u-steps-h" tabIndex={-1} ref={head}><span className="u-steps-of">Step {cur + 1} of {steps.length}</span>{step.title}</h2>
        {step.body}
      </div>
      <div className="u-steps-foot">
        {cur > 0 ? <Button onClick={() => go(steps[cur - 1].key)}>Back</Button> : null}
        {leave ? <Button variant="quiet" onClick={leave.onLeave}>{leave.text}</Button> : null}
        <span className="u-steps-gap" />
        {next ? <>
          {!ready ? <span className="u-steps-why" role="status">{step.ready}</span> : null}
          {step.action}
          <Button variant={step.action ? undefined : "primary"} disabled={!ready} onClick={() => go(next.key)}>Next: {next.title}</Button>
        </> : finish}
      </div>
    </section>
  );
}

/** The last step's summary: what will happen, in a short list, with the number of each. */
export function Review({ items, note }: { items: [ReactNode, ReactNode?][]; note?: ReactNode }) {
  return (
    <div className="u-review">
      <ul>{items.map(([what, n], i) => <li key={i}><span>{what}</span>{n !== undefined ? <strong>{n}</strong> : null}</li>)}</ul>
      {note ? <p className="u-fine">{note}</p> : null}
    </div>
  );
}
