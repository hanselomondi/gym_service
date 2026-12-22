import type { Metadata } from "next";
import { Suspense } from "react";

import { PayDialog } from "@/components/app/payments/pay-dialog";
import { PaymentList } from "@/components/app/payments/payment-list";
import { Skeleton } from "@/components/app/skeleton";
import { Card, EmptyState, Eyebrow, Heading } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { StatusPill } from "@/components/ui/status-pill";
import { ButtonLink } from "@/components/ui/button";
import {
  api,
  type Event as GymEvent,
  type MyPayment,
  type MySubscription,
  type Problem,
} from "@/lib/api";
import { eventWhen, priceLabel } from "@/lib/events";
import type { Notification } from "@/lib/notifications";
import { problemCode } from "@/lib/problem";
import { getMe } from "@/lib/session";
import {
  dayAfter,
  type DurationUnit,
  durationLabel,
  expiryWarning,
  formatDay,
  formatKes,
  formatLongDay,
  gymToday,
  periodProgress,
  type RenewalReason,
  renewalNotice,
} from "@/lib/subscriptions";
import { timeAgo } from "@/lib/visits";

export const metadata: Metadata = { title: "My membership" };

/**
 * Member home: the membership card (days left, the current period on a timeline, what
 * renewing costs, Pay with M-Pesa), an expiry warning in the last 7 days, and payments.
 */
export default function MemberHome({ params }: PageProps<"/g/[slug]/me">) {
  return (
    <Suspense fallback={<Skeleton lines={4} />}>
      <Home params={params} />
    </Suspense>
  );
}

async function Home({ params }: Pick<PageProps<"/g/[slug]/me">, "params">) {
  const { slug } = await params;
  const client = await api(slug);
  const [me, mine, payments, events, latest] = await Promise.all([
    getMe(),
    client.GET("/api/v1/my/subscription/"),
    client.GET("/api/v1/my/payments/"),
    client.GET("/api/v1/events/", { params: { query: { when: "upcoming" } } }),
    client.GET("/api/v1/my/notifications/", { params: { query: { page_size: 3 } } }),
  ]);
  const name = me?.first_name || me?.username;

  let body: React.ReactNode;
  if (mine.data) {
    body = (
      <Membership
        slug={slug}
        sub={mine.data}
        phone={me?.phone_number ?? ""}
        payments={payments.data ?? []}
      />
    );
  } else if (problemCode(mine.error as Problem) === "no-subscription") {
    body = (
      <Card className="p-8">
        <EmptyState title="You're not on a plan yet">
          Ask at the front desk to choose a plan. Once it&apos;s paid you&apos;ll see how many days
          you have left and when it ends, right here.
        </EmptyState>
      </Card>
    );
  } else {
    body = <ProblemNotice problem={mine.error as Problem} />;
  }

  return (
    <>
      <div className="flex flex-col gap-2.5">
        <Eyebrow>Your gym</Eyebrow>
        <Heading as="h1" size="page">
          Welcome back,
          <br />
          <span className="text-lime">{name}</span>
        </Heading>
      </div>
      {body}
      <Latest items={latest.data?.results ?? []} />
      <ComingUp events={(events.data ?? []).filter((e) => e.state === "published").slice(0, 3)} />
    </>
  );
}

/** The newest few notifications, unread ones marked, and a way to the inbox. */
function Latest({ items }: { items: Notification[] }) {
  if (items.length === 0) return null;
  return (
    <Card className="flex flex-col gap-4 p-6.5" role="region" aria-label="Latest">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="m-0 display text-[22px]">Latest</h2>
        <ButtonLink href="/me/inbox" variant="quiet">
          See all
        </ButtonLink>
      </div>
      <ul className="m-0 flex list-none flex-col divide-y divide-line p-0">
        {items.map((item) => (
          <li key={item.id} className="flex flex-col gap-1 py-3">
            <span className="flex flex-wrap items-baseline justify-between gap-2">
              <span className={item.read ? "font-medium" : "font-semibold"}>
                {!item.read && (
                  <span
                    aria-hidden="true"
                    className="mr-2 inline-block size-2 rounded-full bg-lime"
                  />
                )}
                {item.title}
                {!item.read && <span className="sr-only"> (unread)</span>}
              </span>
              <span className="text-xs text-faint">{timeAgo(item.created_at)}</span>
            </span>
            {item.body && <span className="text-sm text-ink-soft">{item.body}</span>}
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** The next few events, with what the member has done about each, and a way to the rest. */
function ComingUp({ events }: { events: GymEvent[] }) {
  if (events.length === 0) return null;
  return (
    <Card className="flex flex-col gap-4 p-6.5" role="region" aria-label="Coming up">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="m-0 display text-[22px]">Coming up</h2>
        <ButtonLink href="/me/events" variant="quiet">
          See all events
        </ButtonLink>
      </div>
      <ul className="m-0 flex list-none flex-col divide-y divide-line p-0">
        {events.map((event) => (
          <li key={event.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
            <div className="flex flex-col gap-1">
              <span className="font-semibold">{event.title}</span>
              <span className="font-mono text-[13px] text-muted">
                {eventWhen(event)} · {priceLabel(event.price_kes)}
              </span>
            </div>
            {event.my_registration?.state === "going" && <StatusPill state="going" />}
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Membership({
  slug,
  sub,
  phone,
  payments,
}: {
  slug: string;
  sub: MySubscription;
  phone: string;
  payments: MyPayment[];
}) {
  const today = gymToday();
  const period = sub.current_period;
  const daysLeft = sub.days_left ?? null;
  const notice = renewalNotice(sub.renewal.reason as RenewalReason, sub.renewal.plan);
  const nextStart = sub.ends_on && sub.ends_on >= today ? dayAfter(sub.ends_on) : today;
  const renewal = sub.renewal.plan;
  const duration = durationLabel(sub.plan.duration_count, sub.plan.duration_unit as DurationUnit);

  return (
    <div className="flex flex-col gap-7">
      {expiryWarning(sub.state, daysLeft) && sub.ends_on && (
        <div
          role="status"
          className="flex flex-wrap items-center gap-3 rounded-[14px] border border-amber-edge bg-amber-deep px-5 py-4 text-[15px] text-amber-soft"
        >
          <svg
            width="20"
            height="20"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            aria-hidden="true"
            className="text-amber"
          >
            <circle cx="12" cy="12" r="9" />
            <path d="M12 7v5l3 2" />
          </svg>
          {daysLeft === 1
            ? `Your membership ends today, ${formatLongDay(sub.ends_on)}. The door won't open for you after today.`
            : `Your membership ends in ${daysLeft} days, on ${formatLongDay(sub.ends_on)}. The door won't open for you after that day.`}
        </div>
      )}

      <Card
        role="region"
        aria-label="Membership"
        className="relative flex flex-col gap-7.5 overflow-hidden p-8.5 max-sm:p-6"
      >
        <div
          aria-hidden="true"
          className="absolute -top-15 -right-15 size-65 rounded-full border-[40px] border-[#1C1F15]"
        />
        <div className="relative flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-col gap-2">
            <span className="eyebrow">Your plan</span>
            <span className="display text-[30px]">
              {sub.plan.name} · {duration}
            </span>
          </div>
          <StatusPill state={sub.state} />
        </div>

        {sub.state === "pending_payment" ? (
          <div className="relative flex flex-col gap-4">
            <p className="m-0 max-w-[460px] text-[15px] leading-relaxed text-ink-soft">
              Your membership starts with your first payment of KES {formatKes(sub.plan.price_kes)}.
              Pay with M-Pesa here or at the front desk; the door opens for you from then.
            </p>
            <PayDialog slug={slug} who="me" mode="prompt" personName="" defaultPhone={phone} />
          </div>
        ) : (
          <>
            <div className="relative flex flex-wrap items-end gap-x-7 gap-y-3">
              <span className="display text-[150px] leading-[.8] text-lime max-sm:text-[110px]">
                {daysLeft ?? 0}
              </span>{" "}
              <span className="pb-1.5 display text-[32px]">
                {daysLeft === 1 ? "day" : "days"} <br />
                left
              </span>
            </div>
            {period && (
              <div className="relative flex flex-col gap-2.5">
                <div className="relative h-2.5 rounded-full bg-line">
                  <div
                    className="absolute inset-y-0 left-0 rounded-full bg-lime"
                    style={{ width: `${periodProgress(period.starts_on, period.ends_on, today)}%` }}
                  />
                </div>
                <div className="flex justify-between font-mono text-[13px] text-muted">
                  <span>Started {formatDay(period.starts_on)}</span>
                  <span className="text-ink">Today {formatDay(today)}</span>
                  <span>Ends {formatDay(period.ends_on)}</span>
                </div>
                {sub.ends_on && sub.ends_on > period.ends_on && (
                  <p className="m-0 text-sm text-ink-soft">
                    This period ends {formatLongDay(period.ends_on)}; you&apos;ve paid up to{" "}
                    <span className="text-ink">{formatLongDay(sub.ends_on)}</span>.
                  </p>
                )}
              </div>
            )}
          </>
        )}

        {sub.state === "suspended" && (
          <p className="relative m-0 rounded-xl border border-amber-edge bg-amber-deep px-4 py-3 text-sm text-amber-soft">
            Your membership is suspended, so the door won&apos;t open for you. Please speak to the
            front desk.
          </p>
        )}

        {sub.state !== "pending_payment" && (
          <div className="relative flex flex-col gap-3 border-t border-line pt-6.5">
            <p className="m-0 max-w-[520px] text-[15px] leading-relaxed text-ink-soft">
              Your next {renewal.name} period costs KES {formatKes(renewal.price_kes)} and starts on{" "}
              {formatLongDay(nextStart)}. Renew early and you keep every day you&apos;ve paid for.
            </p>
            {sub.state !== "cancelled" && (
              <PayDialog slug={slug} who="me" mode="prompt" personName="" defaultPhone={phone} />
            )}
            {notice && (
              <p className="m-0 max-w-[520px] rounded-xl border border-amber-edge bg-amber-deep px-4 py-3 text-sm text-amber-soft">
                {notice}
              </p>
            )}
          </div>
        )}
      </Card>

      <Card className="flex flex-col gap-2 p-6.5" role="region" aria-label="Payments">
        <h2 className="m-0 display text-[22px]">Payments</h2>
        <PaymentList payments={payments} empty="No payments yet." />
      </Card>

      {sub.dependants.length > 0 && (
        <Card className="flex flex-col gap-3 p-6.5">
          <h2 className="m-0 display text-[22px]">Also on your plan</h2>
          <ul className="m-0 flex list-none flex-col gap-2 p-0 text-[15px]">
            {sub.dependants.map((d) => (
              <li key={d.id}>
                {d.first_name} {d.last_name}
              </li>
            ))}
          </ul>
          <p className="m-0 text-[13px] text-muted">
            They use the door with their fingerprint. To change who&apos;s covered, ask at the front
            desk; changes start at your next renewal.
          </p>
        </Card>
      )}
    </div>
  );
}
