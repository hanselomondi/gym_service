import type { Metadata } from "next";
import { Suspense } from "react";

import { Skeleton } from "@/components/app/skeleton";
import { cn } from "@/components/ui/cn";
import { Card, EmptyState, Eyebrow, Heading } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { StatusPill } from "@/components/ui/status-pill";
import { api, type Plan, type Problem } from "@/lib/api";
import { CATEGORY_LABEL, type DurationUnit, formatKes, perDuration } from "@/lib/subscriptions";

import { PlanActions } from "./plan-actions";
import { NewPlanButton } from "./plan-dialog";

export const metadata: Metadata = { title: "Plans" };

/**
 * What the gym sells. Each card shows the price, length, seats, who may use it and how many
 * people are on it, with Edit / Retire / Reinstate. Retired plans are listed last.
 */
export default function PlansPage({ params }: PageProps<"/g/[slug]/admin/plans">) {
  return (
    <Suspense fallback={<Skeleton lines={6} />}>
      <Plans params={params} />
    </Suspense>
  );
}

async function Plans({ params }: Pick<PageProps<"/g/[slug]/admin/plans">, "params">) {
  const { slug } = await params;
  const client = await api(slug);
  const { data, error } = await client.GET("/api/v1/plans/", {
    params: { query: { page_size: 200, ordering: "price_kes" } },
  });

  const header = (extra?: React.ReactNode) => (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="flex flex-col gap-2.5">
        <Eyebrow>What this gym sells</Eyebrow>
        <Heading as="h1" size="page">
          Plans
        </Heading>
      </div>
      {extra}
    </div>
  );

  if (error) {
    return (
      <>
        {header()}
        <ProblemNotice problem={error as Problem} />
      </>
    );
  }

  const plans = data.results;
  const active = plans.filter((p) => p.state === "active");
  const retired = plans.filter((p) => p.state !== "active");
  const byId = new Map(plans.map((p) => [p.id, p]));
  const summary = (p: Plan) => ({ id: p.id, name: p.name });
  const graduationOptions = active.filter((p) => !p.eligibility).map(summary);
  const activeSummaries = active.map(summary);

  return (
    <>
      {header(<NewPlanButton slug={slug} graduationOptions={graduationOptions} />)}
      {plans.length === 0 ? (
        <Card className="p-8">
          <EmptyState title="No plans yet">
            Create the plans you sell, such as a monthly standard plan and a student rate. People
            can then be put on them from People.
          </EmptyState>
        </Card>
      ) : (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(320px,1fr))] gap-5">
          {[...active, ...retired].map((plan) => (
            <PlanCard
              key={plan.id}
              slug={slug}
              plan={plan}
              graduatesTo={plan.graduates_to ? byId.get(plan.graduates_to)?.name : undefined}
              activePlans={activeSummaries}
              graduationOptions={graduationOptions}
            />
          ))}
        </div>
      )}
    </>
  );
}

function PlanCard({
  slug,
  plan,
  graduatesTo,
  activePlans,
  graduationOptions,
}: {
  slug: string;
  plan: Plan;
  graduatesTo?: string;
  activePlans: Array<Pick<Plan, "id" | "name">>;
  graduationOptions: Array<Pick<Plan, "id" | "name">>;
}) {
  const retired = plan.state !== "active";
  const seats = plan.max_seats ?? 1;
  const category = plan.category ?? "standard";
  const facts = [
    seats > 1 ? `Covers up to ${seats} people` : "Covers 1 person",
    plan.eligibility === "student"
      ? `Student ID or under-age-limit ID needed. Moves to ${graduatesTo ?? "another plan"} when that ends.`
      : null,
    plan.is_public ? "Shown on the public site" : "Not shown on the public site",
    retired && plan.replaced_by ? `People on it move to ${plan.replaced_by.name} at renewal` : null,
  ].filter(Boolean);

  return (
    <Card
      role="region"
      aria-label={plan.name}
      className={cn("flex flex-col gap-5 p-6.5", retired && "opacity-75")}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex flex-col gap-1.5">
          <span className="eyebrow">{CATEGORY_LABEL[category] ?? category}</span>
          <h2 className="m-0 display text-[26px]">{plan.name}</h2>
        </div>
        <StatusPill state={plan.state} />
      </div>
      <div className="flex items-baseline gap-2">
        <span className="text-sm text-muted">KES</span>
        <span className="display text-[44px] leading-none">{formatKes(plan.price_kes)}</span>
        <span className="text-sm text-muted">
          {perDuration(plan.duration_count, plan.duration_unit as DurationUnit)}
        </span>
      </div>
      {plan.description && (
        <p className="m-0 text-sm leading-relaxed text-ink-soft">{plan.description}</p>
      )}
      <ul className="m-0 flex list-none flex-col gap-2 p-0 text-sm text-ink-soft">
        {facts.map((fact) => (
          <li key={fact} className="flex gap-2.5">
            <span aria-hidden="true" className="mt-2 size-1.5 flex-none rounded-full bg-lime" />
            {fact}
          </li>
        ))}
      </ul>
      <div className="mt-auto flex flex-col gap-4 border-t border-line pt-4">
        <span className="text-sm">
          <span className="font-mono text-lg text-ink">{plan.subscriber_count}</span>{" "}
          <span className="text-muted">
            {plan.subscriber_count === 1 ? "person on this plan" : "people on this plan"}
          </span>
        </span>
        <PlanActions
          slug={slug}
          plan={plan}
          activePlans={activePlans}
          graduationOptions={graduationOptions}
        />
      </div>
    </Card>
  );
}
