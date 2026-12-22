import type { Metadata } from "next";
import { Suspense } from "react";

import { Skeleton } from "@/components/app/skeleton";
import { Card, EmptyState, Eyebrow, Heading } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { StatusPill } from "@/components/ui/status-pill";
import { api, type Problem } from "@/lib/api";
import { campaignLine } from "@/lib/notifications";

import { CancelCampaignButton } from "./cancel-button";
import { Composer } from "./composer";

export const metadata: Metadata = { title: "Notifications" };

/**
 * Send a message to members or staff, now or later, and see what has gone out. Membership
 * reminders and schedule changes go by themselves; this is for the gym's own news.
 */
export default function NotificationsPage({ params }: PageProps<"/g/[slug]/admin/notifications">) {
  return (
    <>
      <div className="flex flex-col gap-2.5">
        <Eyebrow>Notifications</Eyebrow>
        <Heading as="h1" size="page">
          Send a notification
        </Heading>
      </div>
      <Suspense fallback={<Skeleton lines={8} />}>
        <Notifications params={params} />
      </Suspense>
    </>
  );
}

async function Notifications({
  params,
}: Pick<PageProps<"/g/[slug]/admin/notifications">, "params">) {
  const { slug } = await params;
  const client = await api(slug);
  const [gym, allowance, events, campaigns] = await Promise.all([
    client.GET("/api/v1/public/gyms/{slug}/", { params: { path: { slug } } }),
    client.GET("/api/v1/campaigns/allowance/"),
    client.GET("/api/v1/events/", { params: { query: { when: "upcoming" } } }),
    client.GET("/api/v1/campaigns/", { params: { query: { page_size: 50 } } }),
  ]);
  if (allowance.error) return <ProblemNotice problem={allowance.error as Problem} />;

  const live = (events.data ?? []).filter((e) => e.state === "published");
  const list = campaigns.data?.results ?? [];
  const scheduled = list.filter((c) => c.state === "scheduled");
  const past = list.filter((c) => c.state !== "scheduled");

  return (
    <>
      <Composer
        slug={slug}
        gymName={gym.data?.name ?? slug}
        allowance={allowance.data}
        events={live.map((e) => ({ id: e.id, title: e.title }))}
      />

      {scheduled.length > 0 && (
        <section aria-labelledby="scheduled-heading" className="flex flex-col gap-3">
          <h2 id="scheduled-heading" className="m-0 display text-[22px]">
            Scheduled
          </h2>
          <Card className="divide-y divide-line">
            {scheduled.map((c) => (
              <div
                key={c.id}
                className="flex flex-wrap items-center justify-between gap-3 px-6 py-4"
              >
                <div className="flex min-w-0 flex-col gap-1">
                  <span className="font-semibold">{c.title}</span>
                  <span className="text-sm text-ink-soft">
                    {c.audience_label} · {campaignLine(c)}
                    {c.sms ? " · with SMS" : ""}
                  </span>
                </div>
                {c.available_transitions.includes("cancel") && (
                  <CancelCampaignButton slug={slug} id={c.id} title={c.title} />
                )}
              </div>
            ))}
          </Card>
        </section>
      )}

      <section aria-labelledby="sent-heading" className="flex flex-col gap-3">
        <h2 id="sent-heading" className="m-0 display text-[22px]">
          Sent
        </h2>
        {campaigns.error ? (
          <ProblemNotice problem={campaigns.error as Problem} />
        ) : past.length === 0 ? (
          <Card className="p-8">
            <EmptyState title="Nothing sent yet">
              Messages you send show here, with how many people they reached.
            </EmptyState>
          </Card>
        ) : (
          <Card className="divide-y divide-line">
            {past.map((c) => (
              <div key={c.id} className="flex flex-col gap-1.5 px-6 py-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <span className="font-semibold">{c.title}</span>
                  <StatusPill state={c.state} />
                </div>
                <span className="text-sm text-ink-soft">
                  {c.audience_label} · {campaignLine(c)}
                </span>
                {c.sms_note && <span className="text-sm text-amber">{c.sms_note}</span>}
              </div>
            ))}
          </Card>
        )}
      </section>
    </>
  );
}
