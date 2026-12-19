import type { Metadata } from "next";
import { Suspense } from "react";

import { PayDialog } from "@/components/app/payments/pay-dialog";
import { Skeleton } from "@/components/app/skeleton";
import { Button } from "@/components/ui/button";
import { TextField } from "@/components/ui/field";
import { Card, EmptyState, Eyebrow, Heading, KeyValue } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { StatusPill } from "@/components/ui/status-pill";
import { api, type Problem, type Subscription } from "@/lib/api";
import { localPhone } from "@/lib/payments";
import { requireGymRole } from "@/lib/session";
import { formatKes, formatLongDay } from "@/lib/subscriptions";

export const metadata: Metadata = { title: "Front desk" };

/**
 * Front desk, for staff: find a member by name or phone and take their payment (cash, an
 * M-Pesa code, or a prompt to their phone). Changing plans or people stays with admins.
 */
export default function FrontDesk({ params, searchParams }: PageProps<"/g/[slug]/staff/desk">) {
  return (
    <>
      <div className="flex flex-col gap-2.5">
        <Eyebrow>Take a payment</Eyebrow>
        <Heading as="h1" size="page">
          Front desk
        </Heading>
      </div>
      <Suspense fallback={<Skeleton lines={5} />}>
        <Desk params={params} searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Desk({
  params,
  searchParams,
}: Pick<PageProps<"/g/[slug]/staff/desk">, "params" | "searchParams">) {
  const [{ slug }, query] = await Promise.all([params, searchParams]);
  await requireGymRole(slug, ["staff"]);
  const q = typeof query.q === "string" ? query.q.trim().slice(0, 80) : "";
  const client = await api(slug);
  const [found, today] = await Promise.all([
    q.length >= 2
      ? client.GET("/api/v1/subscriptions/", { params: { query: { search: q, page_size: 20 } } })
      : Promise.resolve(null),
    client.GET("/api/v1/payments/summary/"),
  ]);
  const results = found?.data?.results.filter((s) => s.state !== "cancelled") ?? [];

  return (
    <>
      <Card className="flex flex-col gap-4 px-6 py-5.5">
        <form method="get" role="search" className="flex flex-wrap items-end gap-3">
          <div className="min-w-[240px] flex-1">
            <TextField
              id="desk-q"
              name="q"
              label="Name or phone number"
              defaultValue={q}
              placeholder="Wanjiku, or 0712 345 678"
              autoComplete="off"
            />
          </div>
          <Button type="submit">Find</Button>
        </form>
        {today.data && (
          <p className="m-0 text-sm text-muted">
            Taken today: <span className="text-ink">KES {formatKes(today.data.total_kes)}</span> ·
            cash KES {formatKes(today.data.by_method.cash ?? 0)} · {today.data.count} payment
            {today.data.count === 1 ? "" : "s"}
          </p>
        )}
      </Card>

      {found?.error ? (
        <ProblemNotice problem={found.error as Problem} />
      ) : q.length < 2 ? (
        <Card className="p-8">
          <EmptyState title="Find a member">
            Search by first or last name, or by phone number. Only people on a plan show up; an
            admin puts people on plans.
          </EmptyState>
        </Card>
      ) : results.length === 0 ? (
        <Card className="p-8">
          <EmptyState title={`Nobody on a plan matches "${q}"`}>
            Check the spelling, or try their phone number. If they&apos;re new, an admin has to add
            them and choose their plan first.
          </EmptyState>
        </Card>
      ) : (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(340px,1fr))] gap-5">
          {results.map((sub) => (
            <MemberCard key={sub.id} slug={slug} sub={sub} />
          ))}
        </div>
      )}
    </>
  );
}

function MemberCard({ slug, sub }: { slug: string; sub: Subscription }) {
  const name = [sub.holder.first_name, sub.holder.last_name].filter(Boolean).join(" ") || "Member";
  const first = sub.holder.first_name || name;
  return (
    <Card role="region" aria-label={name} className="flex flex-col gap-4 p-6">
      <div className="flex items-start justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 className="m-0 display text-[22px]">{name}</h2>
          <span className="font-mono text-[13px] text-muted">
            {localPhone(sub.holder.phone_number) || sub.holder.email}
          </span>
        </div>
        <StatusPill state={sub.state} />
      </div>
      <KeyValue
        items={[
          ["Plan", `${sub.plan.name} · KES ${formatKes(sub.plan.price_kes)}`],
          [
            "Paid until",
            sub.ends_on
              ? `${formatLongDay(sub.ends_on)}${
                  sub.days_left ? ` · ${sub.days_left} days left` : " · ended"
                }`
              : "Not paid yet",
          ],
        ]}
      />
      {sub.state === "suspended" && (
        <p className="m-0 text-[13px] text-amber-soft">
          Suspended: paying adds days, but the door stays closed until an admin reinstates them.
        </p>
      )}
      <div className="flex flex-wrap gap-2.5">
        <PayDialog slug={slug} who={{ subscription: sub.id }} mode="cash" personName={first} />
        <PayDialog
          slug={slug}
          who={{ subscription: sub.id }}
          mode="code"
          personName={first}
          triggerVariant="ghost"
        />
        <PayDialog
          slug={slug}
          who={{ subscription: sub.id }}
          mode="prompt"
          personName={first}
          defaultPhone={sub.holder.phone_number}
          triggerVariant="ghost"
        />
      </div>
    </Card>
  );
}
