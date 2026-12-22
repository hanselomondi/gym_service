import { cn } from "./cn";

export type Tone = "good" | "info" | "warn" | "bad" | "neutral" | "strong";

const tones: Record<Tone, string> = {
  good: "bg-lime-deep text-lime border-lime-edge",
  info: "bg-blue-deep text-blue border-blue-edge",
  warn: "bg-amber-deep text-amber border-amber-edge",
  bad: "bg-red-deep text-red-soft border-red-edge",
  neutral: "bg-surface text-muted border-line-strong",
  strong: "bg-lime text-on-lime border-lime",
};

/** Colour for each known state value, across all state machines. Unknown states are neutral. */
const stateTones: Record<string, Tone> = {
  active: "good",
  invited: "info",
  deactivated: "neutral",
  expired: "warn",
  suspended: "warn",
  cancelled: "neutral",
  pending_payment: "info",
  retired: "neutral",
  removed: "neutral",
  revoked: "bad",
  verified: "good",
  pending: "info",
  paid: "good",
  failed: "bad",
  voided: "neutral",
  new: "warn",
  confirmed: "info",
  visited: "good",
  declined: "neutral",
  no_show: "neutral",
  joined: "strong",
  draft: "neutral",
  published: "good",
  going: "good",
  awaiting_payment: "info",
  lapsed: "neutral",
  refund_due: "warn",
  refunded: "neutral",
  scheduled: "info",
  in_service: "good",
  under_maintenance: "warn",
  sent: "good",
};

export function toneForState(state: string): Tone {
  return stateTones[state] ?? "neutral";
}

/** "pending_payment" -> "Pending payment" */
export function stateLabel(state: string): string {
  const words = state.replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** A state shown as a coloured pill. Colour is never the only signal: the label is always visible. */
export function StatusPill({
  state,
  tone,
  label,
  className,
}: {
  state?: string;
  tone?: Tone;
  label?: string;
  className?: string;
}) {
  const resolvedTone = tone ?? (state ? toneForState(state) : "neutral");
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center rounded-full border px-2.5 font-mono text-[10.5px] tracking-[0.08em] whitespace-nowrap uppercase",
        tones[resolvedTone],
        className,
      )}
    >
      {label ?? (state ? stateLabel(state) : "")}
    </span>
  );
}
