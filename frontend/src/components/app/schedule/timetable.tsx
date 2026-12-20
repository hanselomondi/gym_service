"use client";

import { type KeyboardEvent, useId, useRef, useState } from "react";

import { cn } from "@/components/ui/cn";
import { byDay, gymTime, lengthLabel } from "@/lib/schedule";
import { formatLongDay } from "@/lib/subscriptions";

export type TimetableClass = {
  id: string;
  name: string;
  instructor: string;
  starts_at: string;
  minutes: number;
  state: string;
};

/**
 * A week of classes, one day at a time: day tabs (arrow keys move between them), then the
 * day's classes with time, name, coach and length. Opens on today when today is in the week.
 */
export function Timetable({
  days,
  today,
  classes,
}: {
  days: string[];
  today: string;
  classes: TimetableClass[];
}) {
  const [selected, setSelected] = useState(days.includes(today) ? today : days[0]);
  const tabs = useRef<Array<HTMLButtonElement | null>>([]);
  const id = useId();
  const dayClasses = byDay(classes, days)[selected];

  function onKeyDown(event: KeyboardEvent, index: number) {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const next = (index + step + days.length) % days.length;
    setSelected(days[next]);
    tabs.current[next]?.focus();
  }

  return (
    <div className="flex flex-col gap-6">
      <div role="tablist" aria-label="Day" className="flex flex-wrap gap-2">
        {days.map((day, index) => {
          const active = day === selected;
          return (
            <button
              key={day}
              ref={(el) => {
                tabs.current[index] = el;
              }}
              type="button"
              role="tab"
              id={`${id}-tab-${day}`}
              aria-selected={active}
              aria-controls={`${id}-panel`}
              tabIndex={active ? 0 : -1}
              onClick={() => setSelected(day)}
              onKeyDown={(event) => onKeyDown(event, index)}
              className={cn(
                "min-h-11 rounded-full border px-4.5 font-mono text-[13px] tracking-[0.06em] uppercase",
                active
                  ? "border-lime bg-lime text-on-lime"
                  : "border-line-strong text-ink-soft hover:border-lime",
              )}
            >
              {formatLongDay(day).split(" ")[0]}
              {day === today && <span className="sr-only"> (today)</span>}
            </button>
          );
        })}
      </div>
      <div
        role="tabpanel"
        id={`${id}-panel`}
        aria-labelledby={`${id}-tab-${selected}`}
        className="border-t border-line"
      >
        {dayClasses.length === 0 ? (
          <p className="m-0 py-8 text-muted">No classes on {formatLongDay(selected)}.</p>
        ) : (
          <ul className="m-0 list-none p-0">
            {dayClasses.map((item) => {
              const cancelled = item.state === "cancelled";
              return (
                <li
                  key={item.id}
                  className="grid grid-cols-[100px_minmax(0,1fr)_180px_90px] items-center gap-4 border-b border-line py-5 max-md:grid-cols-[80px_minmax(0,1fr)] max-md:gap-y-1"
                >
                  <span className="font-mono text-lg text-lime">{gymTime(item.starts_at)}</span>
                  <span className={cn("display text-2xl", cancelled && "text-muted line-through")}>
                    {item.name}
                  </span>
                  <span className="text-ink-soft max-md:col-start-2">
                    {cancelled ? "Cancelled" : `with ${item.instructor}`}
                  </span>
                  <span className="text-muted max-md:col-start-2">{lengthLabel(item.minutes)}</span>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
}
