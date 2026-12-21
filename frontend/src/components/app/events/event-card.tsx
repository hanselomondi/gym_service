import type { ReactNode } from "react";

import { cn } from "@/components/ui/cn";
import { StatusPill } from "@/components/ui/status-pill";
import { EVENT_STATE_LABEL, eventWhen, priceLabel, spotsLabel } from "@/lib/events";

type CardEvent = {
  title: string;
  description?: string;
  location?: string;
  starts_at: string;
  ends_at: string;
  price_kes: number;
  spots_left?: number | null;
  state?: string;
};

/**
 * One event: when, where, what it costs and how many spots are left, with `children` for
 * what can be done (a member's button, an admin's link). `featured` is the larger card with
 * a lime edge that leads the list. `showState` adds a pill for drafts and cancelled events.
 */
export function EventCard({
  event,
  featured = false,
  showState = false,
  children,
}: {
  event: CardEvent;
  featured?: boolean;
  showState?: boolean;
  children?: ReactNode;
}) {
  const spots = spotsLabel({ spots_left: event.spots_left ?? null });
  const cancelled = event.state === "cancelled";
  const facts = [eventWhen(event), event.location, priceLabel(event.price_kes), spots].filter(
    Boolean,
  );
  return (
    <article
      aria-label={event.title}
      className={cn(
        "flex flex-col gap-4 rounded-[18px] border bg-surface p-6.5",
        featured ? "border-lime" : "border-line",
        cancelled && "opacity-70",
      )}
    >
      {featured && <span className="eyebrow text-lime">Featured</span>}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h3 className={cn("m-0 display", featured ? "text-[34px] leading-none" : "text-[24px]")}>
          {event.title}
        </h3>
        {showState && event.state && event.state !== "published" && (
          <StatusPill state={event.state} label={EVENT_STATE_LABEL[event.state]} />
        )}
      </div>
      <ul className="m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0 font-mono text-[13px] text-ink-soft">
        {facts.map((fact) => (
          <li key={fact}>{fact}</li>
        ))}
      </ul>
      {event.description && (
        <p className="m-0 max-w-[640px] text-[15px] leading-relaxed text-muted">
          {event.description}
        </p>
      )}
      {children}
    </article>
  );
}
