// Requests: ask a team for something, follow what you asked for, and approve what's waiting on you.
// What shows here comes from /api/requests, which sends only these few fields: the person who asked
// and the approver may not be able to open the project.
import { CheckIcon, ClipboardListIcon, SendIcon, Undo2Icon } from "lucide-react";
import { useState } from "react";
import { post } from "@/api";
import { refresh, setData, useData } from "@/data";
import { ago, exact, short } from "@/dates";
import { cn } from "@/lib/utils";
import { setQuery, usePlace } from "@/router";
import { AllDone, Empty, PageHeader, Problem, Spinner, useMe } from "@/components/common";
import { attempt } from "@/components/toast";
import { Badge, FieldRow, Input, Textarea } from "@/components/ui/basics";
import { Button } from "@/components/ui/button";

interface Form { team: string; team_name: string; id: string; name: string; intro: string; approval: boolean }
type ApprovalState = "waiting" | "approved" | "sent_back";
interface Mine {
  key: string; title: string; form: string; team: string; status: string; status_label: string; people: string[];
  due: string | null; asked: string; done_at: string | null; approval: { state: ApprovalState; by: string; reply: string } | null;
}
interface ToApprove {
  key: string; title: string; description: string; project: string; due: string | null; start: string | null;
  asked_by: string; asked_at: string; note: string; state: ApprovalState; decided_at: string | null; reply: string; requested_by: string;
}
interface Page { forms: Form[]; mine: Mine[]; to_approve: ToApprove[]; decided: ToApprove[] }

const PATH = "/requests";
const APPROVAL: Record<ApprovalState, { label: string; variant: "warning" | "success" | "danger" }> = {
  waiting: { label: "Waiting for approval", variant: "warning" },
  approved: { label: "Approved", variant: "success" },
  sent_back: { label: "Sent back", variant: "danger" },
};

export function Requests() {
  const place = usePlace();
  const { data, error, reload } = useData<Page>(PATH);
  const waiting = data?.to_approve.length || 0;
  const tab = place.query.get("tab") || (waiting ? "approve" : "ask");
  const tabs: [string, string][] = [["ask", "Ask a team"], ["mine", "My requests"], ["approve", waiting ? `To approve (${waiting})` : "To approve"]];
  return (
    <div className="flex min-h-full flex-col">
      <PageHeader title="Requests" subtitle="Ask another team for help, follow what you asked for, and approve what's waiting on you.">
        <nav className="-mb-px mt-3 flex gap-1 overflow-x-auto">
          {tabs.map(([k, l]) => (
            <button key={k} type="button" aria-current={tab === k ? "page" : undefined} onClick={() => setQuery({ tab: k })}
              className={cn("h-9 shrink-0 border-b-2 border-transparent px-2.5 text-[13px] font-medium text-muted-foreground hover:text-foreground", tab === k && "border-primary text-foreground")}>{l}</button>
          ))}
        </nav>
      </PageHeader>
      <div className="w-full max-w-3xl px-4 py-5 md:px-6">
        {error ? <Problem error={error} retry={reload} /> : !data ? <Spinner /> : (
          <>
            {tab === "ask" && <Ask forms={data.forms} />}
            {tab === "mine" && <MyRequests rows={data.mine} />}
            {tab === "approve" && <Approve rows={data.to_approve} decided={data.decided} />}
          </>
        )}
      </div>
    </div>
  );
}

function Ask({ forms }: { forms: Form[] }) {
  const me = useMe();
  const [open, setOpen] = useState<string | null>(null);
  if (!forms.length) return <Empty title="No teams take requests yet" icon={<ClipboardListIcon />}>A team's lead can add request forms on the team's Requests tab, such as Tech help or Facilities.</Empty>;
  const teams = [...new Set(forms.map((f) => f.team_name))];
  return (
    <div className="flex flex-col gap-6">
      {teams.map((team) => (
        <section key={team} aria-label={team}>
          <h2 className="mb-2 text-[13px] font-semibold text-muted-foreground">{team}</h2>
          <ul className="overflow-hidden rounded-xl border bg-card">
            {forms.filter((f) => f.team_name === team).map((f) => (
              <li key={f.id} className="border-b last:border-0">
                <button type="button" aria-expanded={open === f.id} onClick={() => setOpen(open === f.id ? null : f.id)}
                  className="flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-muted/50">
                  <span className="min-w-0 flex-1">
                    <span className="block text-[13.5px] font-medium">{f.name}</span>
                    {f.intro && <span className="mt-0.5 block text-[13px] text-muted-foreground">{f.intro}</span>}
                  </span>
                  {f.approval && <Badge variant="outline">Needs approval</Badge>}
                </button>
                {open === f.id && <AskForm form={f} today={me.today} onDone={() => setOpen(null)} />}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

function AskForm({ form, today, onDone }: { form: Form; today: string; onDone: () => void }) {
  const [title, setTitle] = useState("");
  const [details, setDetails] = useState("");
  const [needed, setNeeded] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const ok = await attempt(async () => {
      const page = await post<Page>(PATH, { team: form.team, form: form.id, title, details, needed_by: needed || null });
      setData(PATH, page);
      refresh("/me");
    }, `Sent to ${form.team_name}.`);
    setBusy(false);
    if (ok) { onDone(); setQuery({ tab: "mine" }); }
  };
  return (
    <form onSubmit={(e) => void send(e)} className="flex flex-col gap-3 border-t bg-muted/20 px-4 py-4">
      <FieldRow label="What do you need?"><Input value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={200} autoFocus /></FieldRow>
      <FieldRow label="Details" hint="Where, who, anything they should know"><Textarea value={details} onChange={(e) => setDetails(e.target.value)} rows={4} maxLength={9000} /></FieldRow>
      <FieldRow label="Needed by" hint="Optional" className="max-w-48"><Input type="date" value={needed} min={today} onChange={(e) => setNeeded(e.target.value)} /></FieldRow>
      <p className="text-xs text-muted-foreground">
        {form.team_name} gets this as a task. You'll see its status and who has it here{form.approval ? ", once it's approved" : ""}.
      </p>
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={busy || !title.trim()}><SendIcon />Send request</Button>
        <Button type="button" size="sm" variant="ghost" onClick={onDone}>Cancel</Button>
      </div>
    </form>
  );
}

function MyRequests({ rows }: { rows: Mine[] }) {
  const me = useMe();
  if (!rows.length) return <Empty title="You haven't asked for anything yet">Requests you send from Ask a team show here, with their status and who has them.</Empty>;
  return (
    <ul className="overflow-hidden rounded-xl border bg-card">
      {rows.map((r) => (
        <li key={r.key} className="flex flex-col gap-1 border-b px-4 py-3 last:border-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="min-w-0 flex-1 text-[13.5px] font-medium">{r.title}</span>
            <Badge variant={r.status === "done" ? "success" : r.status === "todo" ? "secondary" : "accent"}>{r.status_label}</Badge>
          </div>
          <p className="text-xs text-muted-foreground">
            {r.team} · {r.form} · asked <time dateTime={r.asked} title={exact(r.asked)}>{ago(r.asked).toLowerCase()}</time>
            {r.people.length > 0 && <> · with {r.people.join(", ")}</>}
            {r.due && <> · needed by {short(r.due, me.today)}</>}
          </p>
          {r.approval && (
            <p className="flex flex-wrap items-center gap-2 text-xs">
              <Badge variant={APPROVAL[r.approval.state].variant}>{APPROVAL[r.approval.state].label}</Badge>
              <span className="text-muted-foreground">by {r.approval.by}</span>
              {r.approval.reply && <span>“{r.approval.reply}”</span>}
            </p>
          )}
        </li>
      ))}
    </ul>
  );
}

function Approve({ rows, decided }: { rows: ToApprove[]; decided: ToApprove[] }) {
  return (
    <div className="flex flex-col gap-6">
      {rows.length ? (
        <ul className="flex flex-col gap-3">{rows.map((r) => <ApprovalCard key={r.key} row={r} />)}</ul>
      ) : <AllDone title="Nothing is waiting on you">When someone asks you to approve a task, it shows up here.</AllDone>}
      {decided.length > 0 && (
        <details className="text-[13px]">
          <summary className="cursor-pointer text-muted-foreground">Recently decided ({decided.length})</summary>
          <ul className="mt-2 overflow-hidden rounded-xl border bg-card">
            {decided.map((r) => (
              <li key={r.key} className="flex flex-wrap items-center gap-2 border-b px-4 py-2.5 last:border-0">
                <span className="min-w-0 flex-1">{r.title} <span className="text-xs text-muted-foreground">· {r.project}</span></span>
                <Badge variant={APPROVAL[r.state].variant}>{APPROVAL[r.state].label}</Badge>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

function ApprovalCard({ row }: { row: ToApprove }) {
  const me = useMe();
  const [sending, setSending] = useState(false);
  const [reply, setReply] = useState("");
  const decide = (approve: boolean) => void attempt(async () => {
    setData(PATH, await post<Page>(`/approvals/${row.key}`, { approve, reply }));
    refresh("/me");
  }, approve ? "Approved." : "Sent back.");
  return (
    <li className="flex flex-col gap-3 rounded-xl border bg-card p-4">
      <div>
        <p className="text-[14px] font-semibold">{row.title}</p>
        <p className="mt-0.5 text-xs text-muted-foreground">
          {row.project} · {row.asked_by} asked <time dateTime={row.asked_at} title={exact(row.asked_at)}>{ago(row.asked_at).toLowerCase()}</time>
          {row.requested_by && row.requested_by !== row.asked_by && <> · requested by {row.requested_by}</>}
          {row.due && <> · due {short(row.due, me.today)}</>}
        </p>
      </div>
      {row.note && <p className="rounded-md bg-muted/50 px-3 py-2 text-[13px]">{row.note}</p>}
      {row.description && <p className="line-clamp-6 whitespace-pre-line text-[13px] text-muted-foreground">{row.description}</p>}
      {sending ? (
        <form className="flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); decide(false); }}>
          <FieldRow label="What needs to change?"><Textarea value={reply} onChange={(e) => setReply(e.target.value)} rows={3} maxLength={1000} required autoFocus /></FieldRow>
          <div className="flex gap-2">
            <Button type="submit" size="sm" variant="outline" disabled={!reply.trim()}><Undo2Icon />Send back</Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => setSending(false)}>Cancel</Button>
          </div>
        </form>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={() => decide(true)}><CheckIcon />Approve</Button>
          <Button size="sm" variant="outline" onClick={() => setSending(true)}><Undo2Icon />Send back…</Button>
        </div>
      )}
    </li>
  );
}
