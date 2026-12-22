import type { Metadata } from "next";
import { Suspense } from "react";

import { EventCard } from "@/components/app/events/event-card";
import { SpotButton } from "@/components/app/events/spot-button";
import { Skeleton } from "@/components/app/skeleton";
import { Card, EmptyState, Eyebrow, Heading } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { api, type Problem } from "@/lib/api";
import { getMe } from "@/lib/session";

export const metadata: Metadata = { title: "Events" };

/** The member's Events tab: every event that hasn't ended, featured ones first. */
export default function EventsPage({ params }: PageProps<"/g/[slug]/me/events">) {
  return (
    <Suspense fallback={<Skeleton lines={6} />}>
      <Events params={params} />
    </Suspense>
  );
}

async function Events({ params }: Pick<PageProps<"/g/[slug]/me/events">, "params">) {
  const { slug } = await params;
  const client = await api(slug);
  const [me, { data, error }] = await Promise.all([
    getMe(),
    client.GET("/api/v1/events/", { params: { query: { when: "upcoming" } } }),
  ]);
  const events = [...(data ?? [])].sort((a, b) => Number(b.is_featured) - Number(a.is_featured));
  const lapsed = events.length > 0 && !events[0].can_join;

  return (
    <>
      <div className="flex flex-col gap-2.5">
        <Eyebrow>What&apos;s on</Eyebrow>
        <Heading as="h1" size="page">
          Events
        </Heading>
        <p className="m-0 text-muted">
          Challenges, hikes and workshops. Tap to take a spot; you can give it up any time before it
          starts.
        </p>
      </div>
      {error && <ProblemNotice problem={error as Problem} />}
      {lapsed && (
        <p
          role="status"
          className="m-0 rounded-xl border border-amber-edge bg-amber-deep px-4 py-3 text-sm text-amber-soft"
        >
          Events are for members with an active plan. Renew on your home page to join.
        </p>
      )}
      {events.length > 0 ? (
        <div className="grid gap-5 md:grid-cols-2">
          {events.map((event) => (
            <div key={event.id} className={event.is_featured ? "md:col-span-2" : undefined}>
              <EventCard event={event} featured={event.is_featured} showState>
                <SpotButton slug={slug} event={event} defaultPhone={me?.phone_number ?? ""} />
              </EventCard>
            </div>
          ))}
        </div>
      ) : (
        !error && (
          <Card className="p-8">
            <EmptyState title="Nothing planned yet">
              When the gym plans a challenge, hike or workshop, it shows here.
            </EmptyState>
          </Card>
        )
      )}
    </>
  );
}
