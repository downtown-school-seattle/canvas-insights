// The rich-text editor, loaded the first time it's needed (TipTap and ProseMirror are the
// biggest part of Docket). Until it arrives, a box the same shape holds its place.
import { lazy, Suspense, type ComponentProps } from "react";
import { cn } from "@/lib/utils";

const Editor = lazy(() => import("./rich").then((m) => ({ default: m.RichEditor })));

export type { RichEditorHandle } from "./rich";

export function RichEditor(props: ComponentProps<typeof Editor>) {
  return (
    <Suspense fallback={<div className={cn("min-h-16 rounded-md border border-input bg-card px-3 py-2 text-sm text-muted-foreground", props.className)} aria-busy="true">{props.placeholder || " "}</div>}>
      <Editor {...props} />
    </Suspense>
  );
}
