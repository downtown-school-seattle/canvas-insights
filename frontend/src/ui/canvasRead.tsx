// Student support (and Patterns) read every current course from Canvas. While that runs, this shows how far it
// has got ("14 of 38 courses"), asked of the server every second; the read itself is the page's own request.

import { useQuery } from "@tanstack/react-query";
import { Progress } from "./basics";

export function ReadingCanvas({ note }: { note?: string }) {
  const p = useQuery<{ progress: { done: number; total: number } | null }>({
    queryKey: ["/api/support/progress"], refetchInterval: 1000, staleTime: 0, gcTime: 0,
  });
  const got = p.data?.progress;
  return (
    <div className="u-stack" role="status" aria-live="polite">
      {got && got.total ? (
        <Progress value={got.done} max={got.total} label={`Reading every current course from Canvas: ${got.done} of ${got.total} courses.`} />
      ) : (
        <Progress value={0} max={1} label="Finding this term's courses in Canvas…" />
      )}
      <p className="u-muted u-small">{note || "Reading many courses at once. After this, Insights keeps it for a while, so the next look is instant."}</p>
    </div>
  );
}
