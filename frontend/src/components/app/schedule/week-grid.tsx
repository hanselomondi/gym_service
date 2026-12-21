import type { ReactNode } from "react";

import { cn } from "@/components/ui/cn";
import { byDay, gymTime, timeRange } from "@/lib/schedule";
import { formatLongDay } from "@/lib/subscriptions";

/** What a block on the grid shows. */
export type GridItem = {
  id: string;
  kind: string;
  name: string;
  state: string;
  starts_at: string;
  ends_at: string;
  minutes: number;
  person: { id: string; first_name: string; last_name: string };
};

/** Lime for classes, quiet olive for shifts, blue for events; the key above the grid. */
export function ScheduleLegend({ events = false }: { events?: boolean }) {
  return (
    <ul className="m-0 flex list-none flex-wrap gap-5 p-0 text-[13px] text-ink-soft">
      <li className="flex items-center gap-2">
        <span aria-hidden="true" className="size-3 rounded-[3px] bg-lime" />
        Class
      </li>
      <li className="flex items-center gap-2">
        <span
          aria-hidden="true"
          className="size-3 rounded-[3px] border border-shift-edge bg-shift-edge"
        />
        Shift
      </li>
      {events && (
        <li className="flex items-center gap-2">
          <span
            aria-hidden="true"
            className="size-3 rounded-[3px] border border-blue-edge bg-blue"
          />
          Event
        </li>
      )}
    </ul>
  );
}

/**
 * The look of one class, shift or event: start time (a range for shifts), name and who.
 * `who` replaces the person's name, e.g. "You" on someone's own week.
 */
export function BlockFace({ item, who }: { item: GridItem; who?: string }) {
  const cancelled = item.state === "cancelled";
  return (
    <>
      <span className="font-mono text-xs">
        {item.kind === "shift" ? timeRange(item) : gymTime(item.starts_at)}
      </span>
      <span className={cn("text-sm font-semibold", cancelled && "line-through")}>{item.name}</span>
      <span className="text-xs opacity-80">
        {cancelled
          ? "Cancelled"
          : item.kind === "event"
            ? "Event"
            : (who ?? item.person.first_name)}
      </span>
    </>
  );
}

/** Block colours by kind; cancelled ones fade back. */
export function blockClasses(item: Pick<GridItem, "kind" | "state">): string {
  return cn(
    "flex w-full flex-col gap-0.5 rounded-[10px] border px-3 py-2.5 text-left",
    item.kind === "class" && "border-lime bg-lime text-on-lime",
    item.kind === "shift" && "border-shift-edge bg-shift text-shift-ink",
    item.kind === "event" && "border-blue-edge bg-blue-deep text-blue",
    item.state === "cancelled" && "opacity-45",
  );
}

/**
 * A week of classes and shifts as seven day columns, earliest first. Scrolls sideways on
 * narrow screens. `renderBlock` replaces the plain block, e.g. with a button that opens it.
 */
export function WeekGrid<T extends GridItem>({
  days,
  today,
  items,
  renderBlock,
  who,
}: {
  days: string[];
  today: string;
  items: T[];
  renderBlock?: (item: T) => ReactNode;
  /** Label for the person on every block, e.g. "You". */
  who?: string;
}) {
  const grouped = byDay(items, days);
  return (
    <div className="overflow-x-auto rounded-[18px] border border-line">
      <div className="grid min-w-[1080px] grid-cols-[repeat(7,minmax(150px,1fr))]">
        {days.map((day) => {
          const isToday = day === today;
          const [weekday, date] = formatLongDay(day).split(" ");
          const dayItems = grouped[day];
          return (
            <section
              key={day}
              aria-label={formatLongDay(day)}
              className="flex min-h-[420px] flex-col border-r border-line last:border-r-0"
            >
              <header
                className={cn(
                  "flex flex-col gap-1 border-b border-line px-3.5 py-3",
                  isToday && "bg-surface-raised",
                )}
              >
                <span className="eyebrow">
                  {weekday}
                  {isToday && " · Today"}
                </span>
                <span className="display text-[26px] leading-none">{date}</span>
              </header>
              <ul className="m-0 flex list-none flex-col gap-2 p-2.5">
                {dayItems.map((item) => (
                  <li key={item.id}>
                    {renderBlock ? (
                      renderBlock(item)
                    ) : (
                      <div className={blockClasses(item)}>
                        <BlockFace item={item} who={who} />
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          );
        })}
      </div>
    </div>
  );
}
