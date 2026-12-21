import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { ShareToWhatsApp } from "@/components/app/events/share-button";
import { Skeleton } from "@/components/app/skeleton";
import { ButtonLink } from "@/components/ui/button";
import { Card, EmptyState, Eyebrow, Heading, KeyValue } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { StatusPill } from "@/components/ui/status-pill";
import { api, type Problem } from "@/lib/api";
import { EVENT_STATE_LABEL, eventWhen, priceLabel, spotsLabel } from "@/lib/events";
import { METHOD_LABEL } from "@/lib/payments";
import { formatKes } from "@/lib/subscriptions";

import { EventControls, GiveSpotButton, SpotControls } from "./event-controls";

export const metadata: Metadata = { title: "Event" };

/** One event: its details, Edit / Publish / Cancel, sharing, and who has a spot. */
export default function EventPage({ params }: PageProps<"/g/[slug]/admin/events/[id]">) {
  return (
    <Suspense fallback={<Skeleton lines={8} />}>
      <EventDetail params={params} />
    </Suspense>
  );
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

async function EventDetail({ params }: Pick<PageProps<"/g/[slug]/admin/events/[id]">, "params">) {
  const { slug, id } = await params;
  if (!UUID.test(id)) notFound();
  const client = await api(slug);
  const [found, spots, people] = await Promise.all([
    client.GET("/api/v1/events/{id}/", { params: { path: { id } } }),
    client.GET("/api/v1/events/{id}/registrations/", { params: { path: { id } } }),
    client.GET("/api/v1/memberships/", {
      params: { query: { role: "client", state: "active", page_size: 200 } },
    }),
  ]);
  if (found.response.status === 404) notFound();
  if (found.error) return <ProblemNotice problem={found.error as Problem} />;
  const event = found.data;
  const registrations = spots.data ?? [];
  const holding = new Set(
    registrations
      .filter((r) => r.state === "going" || r.state === "awaiting_payment")
      .map((r) => r.member.id),
  );
  const members = (people.data?.results ?? [])
    .filter((m) => !holding.has(m.id))
    .map((m) => ({ id: m.id, name: `${m.user.first_name} ${m.user.last_name}`.trim() }));
  const ended = new Date(event.ends_at) <= new Date();
  const live = event.state === "published" && !ended;

  return (
    <>
      <div className="flex flex-col gap-2.5">
        <ButtonLink href="/admin/events" variant="quiet" className="self-start">
          ← All events
        </ButtonLink>
        <Eyebrow>{eventWhen(event)}</Eyebrow>
        <div className="flex flex-wrap items-center gap-3">
          <Heading as="h1" size="page">
            {event.title}
          </Heading>
          <StatusPill state={event.state} label={EVENT_STATE_LABEL[event.state]} />
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
        <Card className="flex flex-col gap-5 p-6.5" role="region" aria-label="Details">
          <KeyValue
            items={[
              ["When", eventWhen(event)],
              ["Where", event.location || "—"],
              ["Price", priceLabel(event.price_kes)],
              [
                "Spots",
                event.capacity
                  ? `${event.going_count} of ${event.capacity} taken · ${spotsLabel(event)}`
                  : `${event.going_count} going · no limit`,
              ],
              ["Sign-ups", event.registration_open ? "Open" : "Closed"],
            ]}
          />
          {event.description && (
            <p className="m-0 text-[15px] leading-relaxed whitespace-pre-line text-ink-soft">
              {event.description}
            </p>
          )}
          <EventControls slug={slug} event={event} ended={ended} />
          {event.state !== "draft" && (
            <div className="flex flex-col gap-2 border-t border-line pt-5">
              <p className="m-0 text-sm text-ink-soft">
                {event.state === "cancelled"
                  ? "Let the gym's WhatsApp group know it's off."
                  : "Post it in the gym's WhatsApp group."}
              </p>
              <ShareToWhatsApp text={event.share_text} />
            </div>
          )}
        </Card>

        <Card className="flex flex-col gap-4 p-6.5" role="region" aria-label="Who's going">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="m-0 display text-[22px]">Who&apos;s going</h2>
            {live && <GiveSpotButton slug={slug} event={event} members={members} />}
          </div>
          {registrations.length === 0 ? (
            <EmptyState title="Nobody yet">
              Members register from the app. You can also give someone a spot here.
            </EmptyState>
          ) : (
            <ul className="m-0 flex list-none flex-col divide-y divide-line p-0">
              {registrations.map((r) => {
                const paid = r.payments.find((p) => p.state !== "pending" && p.state !== "failed");
                return (
                  <li key={r.id} className="flex flex-col gap-2 py-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <span className="font-semibold">
                        {r.member.first_name} {r.member.last_name}
                      </span>
                      <StatusPill state={r.state} label={EVENT_STATE_LABEL[r.state]} />
                    </div>
                    <span className="font-mono text-[13px] text-muted">
                      {r.member.phone_number}
                      {paid && ` · KES ${formatKes(paid.amount_kes)}, ${METHOD_LABEL[paid.method]}`}
                      {r.refund_due_kes > 0 &&
                        ` · refund of KES ${formatKes(r.refund_due_kes)} to send`}
                      {paid?.state === "refunded" && ` · refunded: ${paid.refund_note}`}
                    </span>
                    <SpotControls slug={slug} registration={r} eventTitle={event.title} />
                  </li>
                );
              })}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}
