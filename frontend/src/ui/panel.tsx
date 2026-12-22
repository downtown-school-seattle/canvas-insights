// The side panel: a student, a section or a request opens beside the list,
// so the list stays in view. Which one is open is in the address (?panel=…),
// so Back closes it, a reload keeps it, and a copied link opens it.
// Wide windows dock it to the right; phones bring it up from the bottom.

import { Dialog as RDialog } from "radix-ui";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router";
import { Button, cx } from "./basics";
import * as I from "./icons";

export function useMedia(query: string) {
  const [on, setOn] = useState(() => typeof matchMedia !== "undefined" && matchMedia(query).matches);
  useEffect(() => {
    const m = matchMedia(query);
    const h = () => setOn(m.matches);
    m.addEventListener("change", h);
    return () => m.removeEventListener("change", h);
  }, [query]);
  return on;
}

// Which way the last Next or Previous went, so the panel's page turns that way.
let turn: "next" | "prev" | "" = "";
export function setTurn(dir: "next" | "prev") { turn = dir; }

/** [what's open, open(it), close()]: e.g. open("student:123"). */
export function usePanel(): [string | null, (v: string) => void, () => void] {
  const [params, setParams] = useSearchParams();
  const value = params.get("panel");
  const open = useCallback((v: string) => {
    setParams((p) => { const n = new URLSearchParams(p); n.set("panel", v); return n; }, { replace: !!params.get("panel") });
  }, [setParams, params]);
  const close = useCallback(() => {
    setParams((p) => { const n = new URLSearchParams(p); n.delete("panel"); return n; }, { replace: true });
  }, [setParams]);
  return [value, open, close];
}

/** Lays the page out as list + panel. */
export function WithPanel({ panel, children }: { panel: ReactNode; children: ReactNode }) {
  const wide = !!panel && typeof panel === "object" && (panel as { props?: { wide?: boolean } }).props?.wide;
  return <div className={cx("u-with-panel", !!panel && "open", wide && "wide")}>{<div style={{ minWidth: 0 }}>{children}</div>}{panel}</div>;
}

export function SidePanel({ title, kicker, onClose, children, foot, onPrev, onNext, label, wide, lead }: {
  title: ReactNode; kicker?: ReactNode; onClose: () => void; children: ReactNode; foot?: ReactNode;
  /** Shown before the title: a student's mark, say. */
  lead?: ReactNode;
  onPrev?: () => void; onNext?: () => void; label?: string;
  /** More room, for something with a chart (a student's profile). */
  wide?: boolean;
}) {
  const docked = useMedia("(min-width: 900px)");
  // Escape closes the docked panel (a dialog open over it handles its own).
  useEffect(() => {
    if (!docked) return;
    const h = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || document.querySelector(".u-dialog, .u-menu, .u-find")) return;
      onClose();
    };
    document.addEventListener("keydown", h);
    return () => document.removeEventListener("keydown", h);
  }, [docked, onClose]);

  // A new subject (a new title) turns the page, the way Next or Previous went.
  // Only Next and Previous turn it: a title that changes for another reason (a save) redraws nothing.
  const subject = typeof title === "string" ? title : "";
  // (A panel drawn fresh for the next subject still turns, if Next or Previous brought it.)
  const seen = useRef({ subject, n: turn ? 1 : 0, dir: turn });
  useEffect(() => { turn = ""; }, []);
  if (subject !== seen.current.subject && subject !== "Loading…") {
    if (turn) seen.current = { subject, n: seen.current.n + 1, dir: turn };
    else seen.current = { ...seen.current, subject };
    turn = "";
  }
  const body = <div key={seen.current.n} className={cx("u-panel-turn", seen.current.n ? seen.current.dir : "")}>{children}</div>;

  const head = (Title: (p: { children: ReactNode }) => ReactNode) => (
    <div className="u-panel-head">
      {lead ? <div className="u-panel-lead">{lead}</div> : null}
      <div className="u-grow">
        {kicker ? <p className="u-kicker">{kicker}</p> : null}
        <Title>{title}</Title>
      </div>
      {onPrev || onNext ? (
        <div className="u-panel-nav">
          <Button variant="quiet" icon size="small" aria-label="Previous" title="Previous (k)" disabled={!onPrev} onClick={() => { setTurn("prev"); onPrev?.(); }}><I.Up /></Button>
          <Button variant="quiet" icon size="small" aria-label="Next" title="Next (j)" disabled={!onNext} onClick={() => { setTurn("next"); onNext?.(); }}><I.Down /></Button>
        </div>
      ) : null}
      <Button variant="quiet" icon size="small" aria-label="Close" title="Close (Esc)" onClick={onClose}><I.Close /></Button>
    </div>
  );

  if (docked) {
    return (
      <aside className={cx("u-panel docked", wide && "wide")} aria-label={label || (typeof title === "string" ? title : "Details")}>
        {head(({ children }) => <h2 className="u-panel-title">{children}</h2>)}
        <div className="u-panel-body">{body}</div>
        {foot ? <div className="u-panel-foot">{foot}</div> : null}
      </aside>
    );
  }
  return (
    <RDialog.Root open onOpenChange={(v) => { if (!v) onClose(); }}>
      <RDialog.Portal>
        <RDialog.Overlay className="u-overlay" />
        <RDialog.Content className={cx("u-panel sheet", wide && "wide")} aria-describedby={undefined}>
          {head(({ children }) => <RDialog.Title className="u-panel-title">{children}</RDialog.Title>)}
          <div className="u-panel-body">{body}</div>
          {foot ? <div className="u-panel-foot">{foot}</div> : null}
        </RDialog.Content>
      </RDialog.Portal>
    </RDialog.Root>
  );
}

export function PanelSection({ title, children }: { title?: ReactNode; children: ReactNode }) {
  return <section className="u-panel-sec">{title ? <h3>{title}</h3> : null}{children}</section>;
}
