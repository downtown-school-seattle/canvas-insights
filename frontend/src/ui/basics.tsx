// The everyday pieces: buttons, fields, tags, notices, figures, sheets.
// Each owns its look (ui.css), so pages only arrange them.

import { Switch as RSwitch } from "radix-ui";
import { forwardRef, useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import * as I from "./icons";

const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(" ");
export { cx };

type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "quiet" | "danger" | "default";
  size?: "small";
  icon?: boolean;
  /** While true: disabled, with a spinner and this label (or the usual one). */
  busy?: boolean | string;
};

export const Button = forwardRef<HTMLButtonElement, BtnProps>(function Button(
  { variant = "default", size, icon, busy, className, children, disabled, type = "button", ...rest }, ref) {
  return (
    <button ref={ref} type={type} className={cx("u-btn", variant !== "default" && variant, size, icon && "icon", className)}
      disabled={disabled || !!busy} aria-busy={busy ? true : undefined} {...rest}>
      {busy ? <><span className="u-spin" aria-hidden="true" />{typeof busy === "string" ? busy : children}</> : children}
    </button>
  );
});

export function ButtonLink({ variant = "default", size, className, ...rest }: React.AnchorHTMLAttributes<HTMLAnchorElement> & { variant?: BtnProps["variant"]; size?: "small" }) {
  return <a className={cx("u-btn", variant !== "default" && variant, size, className)} {...rest} />;
}

export function Field({ label, hint, error, children, wide, htmlFor }: { label: ReactNode; hint?: ReactNode; error?: ReactNode; children: ReactNode; wide?: boolean; htmlFor?: string }) {
  return (
    <div className={cx("u-field", wide && "wide")}>
      <label className="u-label" htmlFor={htmlFor}>{label}</label>
      {children}
      {error ? <span className="u-error" role="alert">{error}</span> : hint ? <span className="u-hint">{hint}</span> : null}
    </div>
  );
}

/** A labelled control that wires up its own id. */
export function Labelled({ label, hint, error, wide, children }: { label: ReactNode; hint?: ReactNode; error?: ReactNode; wide?: boolean; children: (id: string) => ReactNode }) {
  const id = useId();
  return <Field label={label} hint={hint} error={error} wide={wide} htmlFor={id}>{children(id)}</Field>;
}

export const TextInput = forwardRef<HTMLInputElement, Omit<InputHTMLAttributes<HTMLInputElement>, "onChange" | "value"> & { value: string; onChange: (v: string) => void }>(
  function TextInput({ value, onChange, className, ...rest }, ref) {
    return <input ref={ref} type="text" className={cx("u-input", className)} value={value ?? ""} onChange={(e) => onChange(e.target.value)} {...rest} />;
  });

export function NumberInput({ value, onChange, min, max, className, ...rest }: Omit<InputHTMLAttributes<HTMLInputElement>, "onChange" | "value" | "min" | "max"> & {
  value: number | "" | null | undefined; onChange: (v: number | "") => void; min?: number; max?: number;
}) {
  return (
    <input type="number" inputMode="numeric" className={cx("u-input narrow", className)} min={min} max={max}
      value={value === null || value === undefined ? "" : String(value)}
      onChange={(e) => onChange(e.target.value === "" ? "" : Number(e.target.value))} {...rest} />
  );
}

/** A long text box. With `keep`, what's typed is kept in this browser as it's typed, and an
 * empty box that had words in it (a closed tab, Canvas reloading the frame) gets them back. */
export function TextArea({ value, onChange, className, keep, ...rest }: Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "onChange" | "value"> & {
  value: string; onChange: (v: string) => void; keep?: string;
}) {
  const slot = keep ? `insights:kept:${keep}` : "";
  const restored = useRef(false);
  useEffect(() => {
    if (!slot || restored.current) return;
    restored.current = true;
    if (value) return;
    try {
      const k = JSON.parse(localStorage.getItem(slot) || "null") as { text: string; at: number } | null;
      if (k?.text && Date.now() - k.at < 3 * 86400000) {
        onChange(k.text);
        import("./toast").then(({ toast }) => toast("Put back what you were typing.", { undo: () => { onChange(""); try { localStorage.removeItem(slot); } catch { /* blocked */ } } }));
      }
    } catch { /* blocked */ }
    // Only on first draw: restoring later would undo someone clearing the box.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slot]);
  useEffect(() => {
    if (!slot || !restored.current) return;
    const t = setTimeout(() => {
      try { if (value) localStorage.setItem(slot, JSON.stringify({ text: value, at: Date.now() })); else localStorage.removeItem(slot); } catch { /* full or blocked */ }
    }, 500);
    return () => clearTimeout(t);
  }, [slot, value]);
  return <textarea className={cx("u-textarea", className)} value={value ?? ""} onChange={(e) => onChange(e.target.value)} {...rest} />;
}

/** Forget a kept text box's words, once they're sent. */
export function forgetKept(keep: string) { try { localStorage.removeItem(`insights:kept:${keep}`); } catch { /* blocked */ } }

export function Select<T extends string>({ value, onChange, options, className, auto, ...rest }: Omit<SelectHTMLAttributes<HTMLSelectElement>, "onChange" | "value"> & {
  value: T; onChange: (v: T) => void; options: readonly (readonly [T, string])[]; auto?: boolean;
}) {
  return (
    <select className={cx("u-select", auto && "auto", className)} value={value} onChange={(e) => onChange(e.target.value as T)} {...rest}>
      {options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
    </select>
  );
}

export function SearchBox({ value, onChange, label, placeholder, inputRef, onKeyDown }: {
  value: string; onChange: (v: string) => void; label: string; placeholder?: string; inputRef?: React.Ref<HTMLInputElement>;
  onKeyDown?: React.KeyboardEventHandler<HTMLInputElement>;
}) {
  return (
    <div className="u-search">
      <I.Search />
      <input ref={inputRef} type="search" className="u-input" value={value} placeholder={placeholder || label} aria-label={label}
        onChange={(e) => onChange(e.target.value)} onKeyDown={onKeyDown} />
    </div>
  );
}

export function Check({ checked, onChange, children, disabled }: { checked: boolean; onChange: (v: boolean) => void; children: ReactNode; disabled?: boolean }) {
  return (
    <label className="u-check">
      <input type="checkbox" checked={!!checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span>{children}</span>
    </label>
  );
}

export function Switch({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: ReactNode; disabled?: boolean }) {
  const id = useId();
  return (
    <span className="u-row">
      <RSwitch.Root id={id} className="u-switch" checked={checked} onCheckedChange={onChange} disabled={disabled}>
        <RSwitch.Thumb className="u-switch-thumb" />
      </RSwitch.Root>
      <label htmlFor={id} className="u-small">{label}</label>
    </span>
  );
}

/** Tick any of a short list, shown as chips. */
export function Chips<T extends { id: string }>({ items, chosen, onChange, label, text }: {
  items: T[]; chosen: string[] | undefined; onChange: (ids: string[]) => void; label: string; text: (it: T) => string;
}) {
  const set = new Set(chosen || []);
  return (
    <div className="u-chips" role="group" aria-label={label}>
      {items.map((it) => (
        <button key={it.id} type="button" className="u-chip" aria-pressed={set.has(it.id)}
          onClick={() => {
            const next = new Set(set);
            if (next.has(it.id)) next.delete(it.id); else next.add(it.id);
            onChange(items.map((x) => x.id).filter((id) => next.has(id)));
          }}>{text(it)}</button>
      ))}
      {!items.length ? <span className="u-fine">None yet</span> : null}
    </div>
  );
}

export function Tag({ tone, children, title }: { tone?: "ink" | "red" | "amber" | "green" | "mark"; children: ReactNode; title?: string }) {
  return <span className={cx("u-tag", tone)} title={title}>{children}</span>;
}

export function Notice({ tone, children, role }: { tone?: "ok" | "error" | "warn"; children: ReactNode; role?: string }) {
  return <div className={cx("u-notice", tone)} role={role ?? (tone === "error" ? "alert" : "status")}>
    {/* One block, so links and text inside run on as a sentence rather than as flex items. */}
    <div>{children}</div>
  </div>;
}

export function Issues({ items }: { items: { level: string; text: string }[] }) {
  if (!items.length) return null;
  return <ul className="u-issues">{items.map((i, n) => <li key={n} className={i.level}>{i.text}</li>)}</ul>;
}

export function Figures({ children }: { children: ReactNode }) {
  return <div className="u-figures">{children}</div>;
}
/** A number that counts to its new value when it changes (not on first draw). */
export function useTween(n: number, ms = 360) {
  const [shown, setShown] = useState(n);
  const from = useRef(n);
  useEffect(() => {
    const a = from.current;
    from.current = n;
    if (a === n || typeof matchMedia === "undefined" || matchMedia("(prefers-reduced-motion: reduce)").matches) { setShown(n); return; }
    let raf = 0;
    const t0 = performance.now();
    const step = (t: number) => {
      const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3);
      setShown(Math.round(a + (n - a) * e));
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [n, ms]);
  return shown;
}

function Counted({ n }: { n: number }) { return <>{useTween(n)}</>; }

export function Figure({ value, label, hot, delta }: { value: ReactNode; label: ReactNode; hot?: boolean; delta?: number | null }) {
  return (
    <div className={cx("u-figure", hot && "hot")}>
      <span className="v">{typeof value === "number" && Number.isInteger(value) ? <Counted n={value} /> : value}</span>
      <span className="l">{label}</span>
      {delta ? <span className={cx("d", delta > 0 ? "up" : "down")}>{delta > 0 ? "+" : ""}{delta} since the build</span> : null}
    </div>
  );
}

export function Sheet({ title, hint, children, foot, flush, id, className, tone }: {
  title?: ReactNode; hint?: ReactNode; children?: ReactNode; foot?: ReactNode; flush?: boolean; id?: string; className?: string;
  /** ask: what's asked of you (a tinted band); setup: how something works, not the work (a sunken well);
      plain: for reference (no box, set quieter). */
  tone?: "ask" | "setup" | "plain";
}) {
  return (
    <section className={cx("u-sheet", flush && "flush", tone, className)} id={id} aria-label={typeof title === "string" ? title : undefined}>
      {title ? <h2 className="u-sheet-h">{title}</h2> : null}
      {hint ? <p className="u-sheet-hint">{typeof hint === "string" ? <Help text={hint} /> : hint}</p> : null}
      {children !== undefined && children !== null ? <div className="u-sheet-body">{children}</div> : null}
      {foot ? <div className="u-sheet-foot">{foot}</div> : null}
    </section>
  );
}

/** Help text on request: its first sentence, and the rest behind "More" when there's much of it. */
export function Help({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const m = text.match(/^(.{40,}?[.!?])\s+(?=[A-Z“"(])/);
  if (!m || text.length - m[1].length < 70) return <>{text}</>;
  return <>{m[1]}{open ? ` ${text.slice(m[0].length)}` : null}
    <button type="button" className="u-help-more" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Less" : "More about this"}</button></>;
}

export function Empty({ title, children }: { title?: ReactNode; children?: ReactNode }) {
  return <div className="u-empty">{title ? <strong>{title}</strong> : null}{children}</div>;
}

// The grey lines shown while a page loads (used by Loading).
function Skeleton({ lines = 6 }: { lines?: number }) {
  return <div className="u-skel" aria-hidden="true">{Array.from({ length: lines }, (_, i) => <span key={i} />)}</div>;
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return <div role="status" aria-live="polite"><span className="u-hide">{label}</span><Skeleton /></div>;
}

export function Progress({ value, max, label }: { value: number; max: number; label: string }) {
  const pct = max ? Math.max(0, Math.min(100, (100 * value) / max)) : 0;
  return (
    <div className="u-stack" style={{ gap: 6 }}>
      <div className="u-progress" role="progressbar" aria-valuemin={0} aria-valuemax={max} aria-valuenow={value} aria-label={label}>
        <span style={{ width: pct + "%" }} />
      </div>
      <span className="u-fine">{label}</span>
    </div>
  );
}

export function PageHead({ kicker, title, actions }: { kicker?: ReactNode; title: ReactNode; actions?: ReactNode }) {
  return (
    <header className="u-head">
      <div>
        {kicker ? <p className="u-kicker">{kicker}</p> : null}
        <h1 className="u-title">{title}</h1>
      </div>
      {actions ? <div className="u-head-actions">{actions}</div> : null}
    </header>
  );
}

export const plural = (n: number, one: string, many?: string) => `${n} ${n === 1 ? one : many || one + "s"}`;
export const pct = (a: number, b: number) => (b ? Math.round((100 * a) / b) + "%" : "–");
