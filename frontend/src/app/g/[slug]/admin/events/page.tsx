import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { EventCard } from "@/components/app/events/event-card";
import { Skeleton } from "@/components/app/skeleton";
import { ButtonLink } from "@/components/ui/button";
import { cn } from "@/components/ui/cn";
import { Card, EmptyState, Eyebrow, Heading } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { api, type Problem } from "@/lib/api";
import { formatKes } from "@/lib/subscriptions";

import { NewEventButton } from "./event-dialog";

export const metadata: Metadata = { title: "Events" };

/**
 * Challenges, hikes and workshops: upcoming ones (drafts included) or past ones, and the
 * refunds still to send after cancelled spots and events.
 */
export default function EventsPage({ params, searchParams }: PageProps<"/g/[slug]/admin/events">) {
  return (
    <Suspense fallback={<Skeleton lines={6} />}>
      <Events params={params} searchParams={searchParams} />
    </Suspense>
  );
}

async function Events({
  params,
  searchParams,
}: Pick<PageProps<"/g/[slug]/admin/events">, "params" | "searchParams">) {
  const [{ slug }, query] = await Promise.all([params, searchParams]);
  const when = query.when === "past" ? "past" : "upcoming";
  const client = await api(slug);
  const [list, refunds] = await Promise.all([
    client.GET("/api/v1/events/", { params: { query: { when } } }),
    client.GET("/api/v1/event-registrations/", { params: { query: { refund: "due" } } }),
  ]);

  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-2.5">
          <Eyebrow>What&apos;s on</Eyebrow>
          <Heading as="h1" size="page">
            Events
          </Heading>
        </div>
        <NewEventButton slug={slug} />
      </div>

      {refunds.data && refunds.data.length > 0 && (
        <Card
          role="region"
          aria-label="Refunds to send"
          className="flex flex-col gap-3 border-amber-edge px-6 py-5.5"
        >
          <h2 className="m-0 display text-[22px]">Refunds to send</h2>
          <p className="m-0 text-sm text-ink-soft">
            Send each one back yourself (M-Pesa or cash), then mark it refunded on the event.
          </p>
          <ul className="m-0 flex list-none flex-col divide-y divide-line p-0">
            {refunds.data.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <span>
                  {r.member.first_name} {r.member.last_name}
                  <span className="text-muted"> · {r.event_title}</span>
                </span>
                <span className="flex items-center gap-3">
                  <span className="font-mono">KES {formatKes(r.refund_due_kes)}</span>
                  <ButtonLink href={`/admin/events/${r.event}`} variant="quiet">
                    Open
                  </ButtonLink>
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <nav aria-label="Which events" className="flex flex-wrap gap-1.5">
        {(["upcoming", "past"] as const).map((tab) => (
          <Link
            key={tab}
            href={tab === "past" ? "/admin/events?when=past" : "/admin/events"}
            aria-current={tab === when ? "page" : undefined}
            className={cn(
              "inline-flex min-h-10 items-center rounded-full border-[1.5px] px-4 text-[13px] font-semibold",
              tab === when
                ? "border-lime bg-lime text-on-lime hover:text-on-lime"
                : "border-line-strong text-ink-soft hover:border-lime hover:text-lime",
            )}
          >
            {tab === "past" ? "Past" : "Upcoming"}
          </Link>
        ))}
      </nav>

      {list.error ? (
        <ProblemNotice problem={list.error as Problem} />
      ) : list.data.length === 0 ? (
        <Card className="p-8">
          <EmptyState title={when === "past" ? "No past events" : "Nothing planned"}>
            {when === "past"
              ? "Events show here once they've ended."
              : "Add a challenge, hike or workshop. It stays a draft until you publish it."}
          </EmptyState>
        </Card>
      ) : (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(320px,1fr))] gap-5">
          {list.data.map((event) => (
            <EventCard key={event.id} event={event} showState>
              <div className="mt-auto flex flex-wrap items-center justify-between gap-3">
                <span className="text-sm text-ink-soft">{event.going_count} going</span>
                <ButtonLink href={`/admin/events/${event.id}`} variant="ghost">
                  Open
                </ButtonLink>
              </div>
            </EventCard>
          ))}
        </div>
      )}
    </>
  );
}
