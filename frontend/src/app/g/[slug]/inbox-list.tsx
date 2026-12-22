"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/cn";
import { Card } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { kindTopic, type Notification } from "@/lib/notifications";
import type { Problem } from "@/lib/problem";
import { timeAgo } from "@/lib/visits";

import { markAllRead, markRead } from "./notification-actions";

/** Opening a notification marks it read, then follows its link if it has one. */
export function InboxList({ slug, items }: { slug: string; items: Notification[] }) {
  const router = useRouter();
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();
  const unread = items.filter((n) => !n.read).length;

  function open(item: Notification) {
    startTransition(async () => {
      if (!item.read) {
        const result = await markRead(slug, item.id);
        if (!result.ok) return setProblem(result.problem);
      }
      if (item.link) router.push(item.link);
    });
  }

  function readAll() {
    startTransition(async () => {
      const result = await markAllRead(slug);
      setProblem(result.ok ? null : result.problem);
    });
  }

  return (
    <div className="flex flex-col gap-3">
      {unread > 0 && (
        <Button variant="quiet" className="self-end" onClick={readAll} disabled={pending}>
          Mark all read
        </Button>
      )}
      {problem && <ProblemNotice problem={problem} />}
      <Card className="overflow-hidden">
        <ul className="m-0 list-none p-0">
          {items.map((item) => (
            <li key={item.id} className="border-b border-line last:border-b-0">
              <button
                type="button"
                onClick={() => open(item)}
                disabled={pending}
                className={cn(
                  "flex w-full cursor-pointer gap-3.5 px-5.5 py-4.5 text-left hover:bg-surface-raised disabled:cursor-wait",
                  !item.read && "bg-lime-deep/40",
                )}
              >
                <span
                  aria-hidden="true"
                  className={cn(
                    "mt-1.5 size-2.5 flex-none rounded-full",
                    item.read ? "bg-transparent" : "bg-lime",
                  )}
                />
                <span className="flex min-w-0 flex-1 flex-col gap-1">
                  <span className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className="font-mono text-[11px] tracking-[0.14em] text-muted uppercase">
                      {kindTopic(item.kind)}
                    </span>
                    <span className="text-xs text-faint">{timeAgo(item.created_at)}</span>
                  </span>
                  <span className={cn("text-[15px]", item.read ? "font-medium" : "font-semibold")}>
                    {item.title}
                    {!item.read && <span className="sr-only"> (unread)</span>}
                  </span>
                  {item.body && (
                    <span className="text-sm leading-relaxed text-ink-soft">{item.body}</span>
                  )}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
