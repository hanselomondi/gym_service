"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { useState, useTransition } from "react";

import { BlockFace, blockClasses } from "@/components/app/schedule/week-grid";
import { Button } from "@/components/ui/button";
import { useConfirm, type ConfirmOptions } from "@/components/ui/confirm-dialog";
import { KeyValue } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { StatusPill } from "@/components/ui/status-pill";
import type { ScheduleItem } from "@/lib/api";
import type { Problem } from "@/lib/problem";
import { gymDay, KIND_LABEL, lengthLabel, relativeDay, timeRange } from "@/lib/schedule";
import { formatLongDay } from "@/lib/subscriptions";

import { type ActionResult, runItemTransition, stopRepeating } from "./actions";
import { type ClassTypeOption, ItemDialog, type PersonOption } from "./item-dialog";

/**
 * A block on the admin's week. Opening it shows the details and what can be done: change
 * it, cancel or reinstate this one, or stop a weekly one. Each change asks first.
 */
export function ItemPanel({
  slug,
  item,
  today,
  classTypes,
  people,
}: {
  slug: string;
  item: ScheduleItem;
  today: string;
  classTypes: ClassTypeOption[];
  people: PersonOption[];
}) {
  const confirm = useConfirm();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();
  const day = gymDay(item.starts_at);
  const weekday = formatLongDay(day).split(" ")[0];
  const who = `${item.person.first_name} ${item.person.last_name}`.trim();
  const transitions = item.available_transitions;
  // Only things that haven't started can change; the API offers cancel or reinstate then.
  const upcoming = transitions.length > 0;

  async function run(options: ConfirmOptions, action: () => Promise<ActionResult>) {
    if (!(await confirm(options))) return;
    setProblem(null);
    startTransition(async () => {
      const result = await action();
      if (result.ok) setOpen(false);
      else setProblem(result.problem);
    });
  }

  const cancel = () =>
    run(
      {
        title: `Cancel ${item.name} on ${formatLongDay(day)}?`,
        body: `Just this one. It stays on the schedule marked cancelled${item.kind === "class" ? ", and the public timetable shows it as cancelled" : ""}. You can reinstate it.`,
        confirmLabel: "Cancel this one",
        danger: true,
      },
      () => runItemTransition(slug, item.id, "cancel"),
    );

  const reinstate = () =>
    run(
      {
        title: `Reinstate ${item.name} on ${formatLongDay(day)}?`,
        body: `It goes back on the schedule with ${item.person.first_name}, unless they've been booked for that time since.`,
        confirmLabel: "Reinstate",
      },
      () => runItemTransition(slug, item.id, "reinstate"),
    );

  const stop = () =>
    run(
      {
        title: `Stop ${item.name} every ${weekday}?`,
        body: `This one and every ${weekday} after it come off the schedule. Earlier weeks stay. To bring it back, add it again.`,
        confirmLabel: "Stop repeating",
        danger: true,
      },
      () => stopRepeating(slug, item.id),
    );

  return (
    <>
      <Dialog.Root open={open} onOpenChange={(next) => !pending && setOpen(next)}>
        <Dialog.Trigger asChild>
          <button
            type="button"
            className={`${blockClasses(item)} cursor-pointer hover:brightness-110 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-lime`}
          >
            <BlockFace item={item} />
          </button>
        </Dialog.Trigger>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-40 bg-[rgba(5,6,4,.72)]" />
          <Dialog.Content className="fixed top-1/2 left-1/2 z-40 flex max-h-[calc(100dvh-32px)] w-[calc(100%-32px)] max-w-[480px] -translate-x-1/2 -translate-y-1/2 flex-col gap-5 overflow-y-auto rounded-[18px] border border-line-strong bg-surface p-7 shadow-[0_24px_60px_rgba(0,0,0,.6)] max-sm:p-5">
            <div className="flex items-start justify-between gap-3">
              <div className="flex flex-col gap-1.5">
                <span className="eyebrow">{KIND_LABEL[item.kind] ?? item.kind}</span>
                <Dialog.Title className="m-0 display text-[26px]">{item.name}</Dialog.Title>
              </div>
              <StatusPill state={item.state} />
            </div>
            <Dialog.Description className="sr-only">
              {item.name} on {formatLongDay(day)}
            </Dialog.Description>
            <KeyValue
              items={[
                ["When", `${relativeDay(day, today)} · ${timeRange(item)}`],
                ["Length", lengthLabel(item.minutes)],
                [item.kind === "class" ? "Coach" : "Who", who],
                ["Repeats", item.weekly ? `Every ${weekday}` : "Just this once"],
              ]}
            />
            {problem && <ProblemNotice problem={problem} />}
            <div className="flex flex-wrap gap-2.5 border-t border-line pt-4">
              {upcoming && (
                <Button
                  variant="ghost"
                  disabled={pending}
                  onClick={() => {
                    setOpen(false);
                    setEditing(true);
                  }}
                >
                  Change
                </Button>
              )}
              {transitions.includes("cancel") && (
                <Button variant="ghost" disabled={pending} onClick={cancel}>
                  Cancel this one
                </Button>
              )}
              {transitions.includes("reinstate") && (
                <Button variant="ghost" disabled={pending} onClick={reinstate}>
                  Reinstate
                </Button>
              )}
              {upcoming && item.weekly && (
                <Button variant="ghost" disabled={pending} onClick={stop}>
                  Stop repeating
                </Button>
              )}
              <Dialog.Close asChild>
                <Button variant="quiet" disabled={pending} className="ml-auto">
                  Close
                </Button>
              </Dialog.Close>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
      {editing && (
        <ItemDialog
          slug={slug}
          item={item}
          day={day}
          classTypes={classTypes}
          people={people}
          open={editing}
          onOpenChange={setEditing}
        />
      )}
    </>
  );
}
