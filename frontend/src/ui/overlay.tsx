// Things that open over the page: dialogs (and a confirm() that reads well),
// menus, popovers and tooltips. Radix handles focus, Escape and screen
// readers; ui.css gives them the look.

import { Dialog as RDialog, DropdownMenu, Popover as RPopover, Tooltip } from "radix-ui";
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from "react";
import { Button, cx } from "./basics";

export function Dialog({ open, onOpenChange, title, description, children, foot, wide }: {
  open: boolean; onOpenChange: (v: boolean) => void; title: ReactNode; description?: ReactNode; children?: ReactNode; foot?: ReactNode; wide?: boolean;
}) {
  // Whatever had focus gets it back on closing; Radix only does that for its own Trigger.
  const opener = useRef<Element | null>(null);
  return (
    <RDialog.Root open={open} onOpenChange={onOpenChange}>
      <RDialog.Portal>
        <RDialog.Overlay className="u-dialog-overlay" />
        <RDialog.Content className={cx("u-dialog", wide && "wide")} aria-describedby={description ? undefined : undefined}
          onOpenAutoFocus={() => { opener.current = document.activeElement; }}
          onCloseAutoFocus={() => { if (opener.current instanceof HTMLElement && opener.current.isConnected) opener.current.focus(); }}>
          <RDialog.Title className="u-dialog-title">{title}</RDialog.Title>
          {description ? <RDialog.Description className="u-dialog-desc">{description}</RDialog.Description> : <RDialog.Description className="u-hide">{title}</RDialog.Description>}
          {children}
          {foot ? <div className="u-dialog-foot">{foot}</div> : null}
        </RDialog.Content>
      </RDialog.Portal>
    </RDialog.Root>
  );
}

type ConfirmOpts = { title: string; body?: ReactNode; yes?: string; no?: string; danger?: boolean };
const ConfirmCtx = createContext<(o: ConfirmOpts) => Promise<boolean>>(async () => false);

/** const confirm = useConfirm(); if (await confirm({title, body, yes})) … */
export function useConfirm() {
  return useContext(ConfirmCtx);
}

export function ConfirmProvider({ children }: { children: ReactNode }) {
  const [opts, setOpts] = useState<ConfirmOpts | null>(null);
  const resolver = useRef<(v: boolean) => void>(() => {});
  const ask = useCallback((o: ConfirmOpts) => new Promise<boolean>((res) => { resolver.current = res; setOpts(o); }), []);
  const done = (v: boolean) => { resolver.current(v); setOpts(null); };
  return (
    <ConfirmCtx.Provider value={ask}>
      {children}
      <Dialog open={!!opts} onOpenChange={(v) => { if (!v) done(false); }} title={opts?.title || ""} description={opts?.body}
        foot={<>
          <Button variant="quiet" onClick={() => done(false)}>{opts?.no || "Cancel"}</Button>
          <Button variant={opts?.danger ? "danger" : "primary"} onClick={() => done(true)} autoFocus>{opts?.yes || "Go ahead"}</Button>
        </>} />
    </ConfirmCtx.Provider>
  );
}

export type MenuItem = { label: ReactNode; onSelect?: () => void; href?: string; current?: boolean; disabled?: boolean } | "sep" | { heading: string };

export function Menu({ trigger, items, align = "start" }: { trigger: ReactNode; items: MenuItem[]; align?: "start" | "end" }) {
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>{trigger}</DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content className="u-menu" align={align} sideOffset={6}>
          {items.map((it, i) => {
            if (it === "sep") return <DropdownMenu.Separator key={i} className="u-menu-sep" />;
            if ("heading" in it) return <DropdownMenu.Label key={i} className="u-menu-label">{it.heading}</DropdownMenu.Label>;
            return it.href ? (
              <DropdownMenu.Item key={i} asChild disabled={it.disabled} onSelect={it.onSelect}>
                <a className="u-menu-item" href={it.href} aria-current={it.current ? "page" : undefined}>{it.label}</a>
              </DropdownMenu.Item>
            ) : (
              <DropdownMenu.Item key={i} className="u-menu-item" disabled={it.disabled} onSelect={it.onSelect}>{it.label}</DropdownMenu.Item>
            );
          })}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

export function Popover({ trigger, children, open, onOpenChange, align = "end", label, className }: {
  trigger: ReactNode; children: ReactNode; open?: boolean; onOpenChange?: (v: boolean) => void; align?: "start" | "end" | "center"; label?: string; className?: string;
}) {
  return (
    <RPopover.Root open={open} onOpenChange={onOpenChange}>
      <RPopover.Trigger asChild>{trigger}</RPopover.Trigger>
      <RPopover.Portal>
        <RPopover.Content className={"u-pop" + (className ? " " + className : "")} align={align} sideOffset={6} aria-label={label} collisionPadding={10}>{children}</RPopover.Content>
      </RPopover.Portal>
    </RPopover.Root>
  );
}

export function Tip({ text, children }: { text: ReactNode; children: ReactNode }) {
  if (!text) return <>{children}</>;
  return (
    <Tooltip.Root delayDuration={350}>
      <Tooltip.Trigger asChild>{children}</Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Content className="u-tip" sideOffset={6} collisionPadding={8}>{text}</Tooltip.Content>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}

export const TipProvider = Tooltip.Provider;
