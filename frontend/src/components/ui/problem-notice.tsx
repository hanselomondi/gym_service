import type { Problem } from "@/lib/problem";
import { problemMessage } from "@/lib/problem";

/** Shows an API error (RFC 9457 problem details) as plain words, with what to do next. */
export function ProblemNotice({ problem }: { problem: Problem | undefined | null }) {
  const { title, detail } = problemMessage(problem);
  return (
    <div
      role="alert"
      className="rounded-[14px] border border-amber-edge bg-amber-deep px-5 py-4 text-amber-soft"
    >
      <p className="m-0 font-semibold">{title}</p>
      {detail && <p className="m-0 mt-1 text-sm">{detail}</p>}
    </div>
  );
}
