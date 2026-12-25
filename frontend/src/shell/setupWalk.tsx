// Setting up Insights, a step at a time: Getting started opens each step's page with ?setup=<step>, and a bar
// at the foot of that page says where the admin is, marks a step done, and opens the next step's page.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router";
import { api } from "../lib/api";
import { boot } from "../lib/boot";
import { Button } from "../ui/basics";
import { toast } from "../ui/toast";

/** A step's page, opened as part of the walk-through. */
export function walkHref(href: string, key: string): string {
  const [path, hash] = href.split("#");
  const base = hash ? `${path.replace(/\/$/, "")}/${hash}` : path;
  return `${base}${base.includes("?") ? "&" : "?"}setup=${encodeURIComponent(key)}`;
}

export function SetupWalk() {
  const [params, setParams] = useSearchParams();
  const key = params.get("setup");
  const on = !!key && boot().user.admin;
  const q = useQuery<any>({ queryKey: ["/api/setup/steps"], enabled: on });
  const qc = useQueryClient();
  const nav = useNavigate();
  if (!on || !q.data) return null;
  const steps: any[] = q.data.steps;
  const i = steps.findIndex((s) => s.key === key);
  if (i < 0) return null;
  const st = steps[i];
  const next = steps.slice(i + 1).find((s) => !s.done) || steps[i + 1];
  const prev = steps[i - 1];
  const mark = async () => {
    try { qc.setQueryData(["/api/setup/steps"], await api<any>("/api/setup/steps", { key: st.key, done: !st.done })); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
  };
  return (
    <aside className="u-walk" aria-label="Setting up Insights">
      <p className="u-walk-where"><span className="u-steps-of">Setting up Insights, step {i + 1} of {steps.length}{st.done ? ", done" : ""}</span><strong>{st.title}</strong></p>
      <div className="u-walk-do">
        {st.mark ? <Button variant="quiet" onClick={mark}>{st.done ? "Not done yet" : "Mark done"}</Button> : null}
        {prev ? <Button onClick={() => nav(walkHref(prev.href, prev.key))}>Back</Button> : null}
        <Button variant="quiet" onClick={() => setParams((p) => { const n = new URLSearchParams(p); n.delete("setup"); return n; })}>Stop here</Button>
        {next ? <Button variant="primary" onClick={() => nav(walkHref(next.href, next.key))}>Next: {next.title}</Button>
          : <Button variant="primary" onClick={() => nav("/settings/admins")}>Back to Getting started</Button>}
      </div>
    </aside>
  );
}
