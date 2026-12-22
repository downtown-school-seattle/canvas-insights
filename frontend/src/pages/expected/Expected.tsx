// Student questions: what students asked about an assignment ("How much is
// enough?" and the like) from its What's expected card, privately. Answer
// first; the answer goes to the student as a Canvas message from you, and,
// if you choose, onto the assignment's card for the class without their name.
// Below: what you answered lately.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { appName } from "../../lib/boot";
import { ago } from "../../lib/time";
import { remember } from "../../shell/Find";
import { Asked, FullHeading } from "../../ui/asked";
import { Button, Check, Empty, Loading, Notice, PageHead, Sheet, TextArea } from "../../ui/basics";
import { toast } from "../../ui/toast";
import "./expected.css";

type Q = { id: string; course_id: number; assignment_id: number; assignment: string; student: string; kind: string; label: string;
  note: string; at: string; answer: string; answered_by: string; answered_at: string; shared: boolean; messaged: boolean; link: string };

function AnswerBox({ q, onDone }: { q: Q; onDone: (q: Q) => void }) {
  const [text, setText] = useState("");
  const [share, setShare] = useState(true);
  const [busy, setBusy] = useState(false);
  const send = async () => {
    setBusy(true);
    try {
      const out = await api<{ question: Q }>(`/api/expected/questions/${encodeURIComponent(q.id)}/answer`, { answer: text, share, message: true });
      toast(out.question.messaged ? `Sent to ${q.student}.` : `Saved. Canvas didn't send the message, so ${q.student} sees it on the assignment.`);
      onDone(out.question);
    } catch (e) { toast((e as Error).message, { kind: "error" }); }
    setBusy(false);
  };
  return (
    <div className="wxq-answer">
      <TextArea rows={3} maxLength={1500} value={text} onChange={setText} aria-label={`Your answer to ${q.student}`} placeholder="Your answer, e.g. No: 1–2 notes on the pages where something stands out is plenty." />
      <Check checked={share} onChange={setShare}>Add it to the assignment's card for the class, without {q.student.split(" ")[0] || "their"}'s name (others probably wonder too)</Check>
      <div className="u-row"><Button variant="primary" busy={busy && "Sending…"} disabled={!text.trim()} onClick={send}>Send answer</Button>
        <span className="u-fine">{q.student} gets it as a Canvas message from you, and on the assignment.</span></div>
    </div>
  );
}

export default function Expected() {
  const qc = useQueryClient();
  const q = useQuery<{ on: boolean; open: Q[]; answered: Q[] }>({ queryKey: ["/api/expected/questions"] });
  useEffect(() => { document.title = `Student questions · ${appName()}`; remember("Student questions"); }, []);
  const head = <PageHead kicker="Courses" title="Student questions" />;
  if (q.isPending) return <>{head}<Loading /></>;
  if (q.error) return <>{head}<Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  const done = () => qc.invalidateQueries({ queryKey: ["/api/expected/questions"] });
  return (
    <div className="wxq-page u-stack">
      {head}
      {!d.on ? <Notice>What's expected is switched off, so students can't ask new questions. Anything already asked is still here.</Notice> : null}
      <Asked lede="Students asked these from an assignment's What's expected card. Only you and the course's other teachers see them."
        none="No questions waiting. Students ask from the card under an assignment in Canvas."
        items={d.open.map((x) => ({ key: x.id, title: x.label, sub: `${x.assignment || "an assignment"}, ${x.student}, ${ago(x.at)}`,
          body: <>{x.note ? <p className="wxq-note">“{x.note}”</p> : null}<AnswerBox q={x} onDone={done} /></> }))} />
      <FullHeading>Answered in the last 30 days</FullHeading>
      {d.answered.length ? <Sheet flush>
        <ul className="wxq-list">{d.answered.map((x) => <li key={x.id}>
          <p className="wxq-q"><strong>{x.label}</strong>{x.note ? ` “${x.note}”` : ""} <span className="u-fine">{x.student} · <a href={x.link} target="_blank" rel="noopener noreferrer">{x.assignment || "the assignment"}</a></span></p>
          <p className="wxq-a">{x.answer}</p>
          <p className="u-fine">{x.answered_by}, {ago(x.answered_at)}{x.shared ? " · on the card for the class" : ""}{x.messaged ? " · sent as a Canvas message" : ""}</p>
        </li>)}</ul>
      </Sheet> : <Empty>Nothing answered yet.</Empty>}
    </div>
  );
}
