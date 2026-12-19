import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Skeleton } from "@/components/app/skeleton";
import { cn } from "@/components/ui/cn";
import { Card, EmptyState, Eyebrow, Heading } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { StatusPill } from "@/components/ui/status-pill";
import { api, type DaySummary, type Payment, type Problem } from "@/lib/api";
import { METHOD_LABEL, PAYMENT_STATE_LABEL } from "@/lib/payments";
import { formatDay, formatKes, gymToday } from "@/lib/subscriptions";

export const metadata: Metadata = { title: "Payments" };

const TABS = [
  { label: "All", query: {} },
  { label: "Cash", query: { method: "cash" } },
  { label: "M-Pesa", query: { method: "mpesa_prompt" } },
  { label: "M-Pesa codes", query: { method: "mpesa_code" } },
  { label: "Waiting", query: { state: "pending" } },
  { label: "Failed", query: { state: "failed" } },
  { label: "Voided", query: { state: "voided" } },
] as const;

const METHODS = ["cash", "mpesa_prompt", "mpesa_code"] as const;
const STATES = ["pending", "paid", "failed", "voided"] as const;
type Filter = {
  method?: (typeof METHODS)[number];
  state?: (typeof STATES)[number];
  member?: string;
};
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

function pick<T extends string>(allowed: readonly T[], value: unknown): T | undefined {
  return allowed.find((a) => a === value);
}

/**
 * Money in, newest first, with today's total by method for cashing up. Payments are taken
 * from a person's details (People) or at the front desk; voiding is there too.
 */
export default function PaymentsPage({
  params,
  searchParams,
}: PageProps<"/g/[slug]/admin/payments">) {
  return (
    <>
      <div className="flex flex-col gap-2.5">
        <Eyebrow>Money in</Eyebrow>
        <Heading as="h1" size="page">
          Payments
        </Heading>
      </div>
      <Suspense fallback={<Skeleton lines={6} />}>
        <Payments params={params} searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Payments({
  params,
  searchParams,
}: Pick<PageProps<"/g/[slug]/admin/payments">, "params" | "searchParams">) {
  const [{ slug }, query] = await Promise.all([params, searchParams]);
  const filter: Filter = {
    method: pick(METHODS, query.method),
    state: pick(STATES, query.state),
    member: typeof query.member === "string" && UUID.test(query.member) ? query.member : undefined,
  };
  const cursor = typeof query.cursor === "string" ? query.cursor : undefined;
  const client = await api(slug);
  const [list, today] = await Promise.all([
    client.GET("/api/v1/payments/", {
      params: { query: { ...filter, ...(cursor ? { cursor } : {}), page_size: 50 } },
    }),
    client.GET("/api/v1/payments/summary/"),
  ]);
  if (list.error) return <ProblemNotice problem={list.error as Problem} />;

  const base = `/g/${slug}/admin/payments`;
  const hrefFor = (q: Filter & { cursor?: string }) => {
    const sp = new URLSearchParams(Object.entries(q).filter(([, v]) => v) as [string, string][]);
    const qs = sp.toString();
    return qs ? `${base}?${qs}` : base;
  };
  const next = list.data.next ? new URL(list.data.next).searchParams.get("cursor") : null;

  return (
    <>
      {today.data && <Today summary={today.data} />}
      <Card className="flex min-w-0 flex-col gap-4 px-6 py-5.5">
        <nav aria-label="Filter payments" className="flex flex-wrap gap-1.5">
          {TABS.map((tab) => {
            const q = { ...(tab.query as Filter), member: filter.member };
            const current = q.method === filter.method && q.state === filter.state;
            return (
              <Link
                key={tab.label}
                href={hrefFor(q)}
                aria-current={current ? "page" : undefined}
                className={cn(
                  "inline-flex min-h-10 items-center rounded-full border-[1.5px] px-4 text-[13px] font-semibold",
                  current
                    ? "border-lime bg-lime text-on-lime hover:text-on-lime"
                    : "border-line-strong text-ink-soft hover:border-lime hover:text-lime",
                )}
              >
                {tab.label}
              </Link>
            );
          })}
        </nav>
        {filter.member && (
          <p className="m-0 text-sm text-muted">
            Showing {list.data.results[0]?.holder_name ?? "one person"}&apos;s payments.{" "}
            <Link
              href={hrefFor({ method: filter.method, state: filter.state })}
              className="text-lime hover:text-lime-hover"
            >
              Show everyone
            </Link>
          </p>
        )}
        {list.data.results.length === 0 ? (
          <EmptyState title="No payments here">
            Payments show up here once they&apos;re recorded from a person&apos;s details or at the
            front desk.
          </EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] border-collapse text-left text-sm">
              <thead>
                <tr className="eyebrow">
                  <th className="py-2.5 pr-3 font-normal">Date</th>
                  <th className="py-2.5 pr-3 font-normal">Person</th>
                  <th className="py-2.5 pr-3 font-normal">For</th>
                  <th className="py-2.5 pr-3 font-normal">How</th>
                  <th className="py-2.5 pr-3 text-right font-normal">KES</th>
                  <th className="py-2.5 pr-3 font-normal">State</th>
                  <th className="py-2.5 font-normal">Taken by</th>
                </tr>
              </thead>
              <tbody>
                {list.data.results.map((p) => (
                  <Row key={p.id} slug={slug} payment={p} />
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="flex flex-wrap gap-3 text-sm">
          {cursor && (
            <Link href={hrefFor(filter)} className="text-lime hover:text-lime-hover">
              Newest
            </Link>
          )}
          {next && (
            <Link
              href={hrefFor({ ...filter, cursor: next })}
              className="text-lime hover:text-lime-hover"
            >
              Older payments
            </Link>
          )}
        </div>
      </Card>
    </>
  );
}

function Today({ summary }: { summary: DaySummary }) {
  const mpesa = (summary.by_method.mpesa_prompt ?? 0) + (summary.by_method.mpesa_code ?? 0);
  const isToday = summary.day === gymToday();
  const stats: Array<[string, string]> = [
    [isToday ? "Taken today" : `Taken on ${formatDay(summary.day)}`, formatKes(summary.total_kes)],
    ["Cash", formatKes(summary.by_method.cash ?? 0)],
    ["M-Pesa", formatKes(mpesa)],
    ["Payments", String(summary.count)],
  ];
  return (
    <section
      aria-label="Today"
      className="grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-4"
    >
      {stats.map(([label, value], i) => (
        <Card key={label} className="flex flex-col gap-2 px-6 py-5">
          <span className="eyebrow">{label}</span>
          <span
            className={cn(
              "display leading-none",
              i === 0 ? "text-[40px] text-lime" : "text-[32px]",
            )}
          >
            {i < 3 ? <span className="mr-1.5 text-[15px] text-muted">KES</span> : null}
            {value}
          </span>
        </Card>
      ))}
    </section>
  );
}

function Row({ slug, payment: p }: { slug: string; payment: Payment }) {
  return (
    <tr className="border-t border-line align-top">
      <td className="py-3 pr-3 font-mono text-[13px] whitespace-nowrap text-muted">
        {formatDay((p.paid_at ?? p.created_at).slice(0, 10))}
      </td>
      <td className="py-3 pr-3">
        {p.member ? (
          <Link
            href={`/g/${slug}/admin/people?person=${p.member}`}
            className="font-semibold hover:text-lime"
          >
            {p.holder_name}
          </Link>
        ) : (
          p.holder_name
        )}
        <div className="font-mono text-xs text-muted">{p.reference}</div>
      </td>
      <td className="py-3 pr-3">
        {p.plan.name}
        {p.period_count > 1 ? ` × ${p.period_count}` : ""}
      </td>
      <td className="py-3 pr-3">
        {METHOD_LABEL[p.method] ?? p.method}
        {p.mpesa_receipt && <div className="font-mono text-xs text-muted">{p.mpesa_receipt}</div>}
      </td>
      <td className="py-3 pr-3 text-right font-semibold tabular-nums">{formatKes(p.amount_kes)}</td>
      <td className="py-3 pr-3">
        <StatusPill state={p.state} label={PAYMENT_STATE_LABEL[p.state] ?? p.state} />
        {p.state === "failed" && p.failure_reason && (
          <div className="mt-1 max-w-[220px] text-xs text-red-soft">{p.failure_reason}</div>
        )}
      </td>
      <td className="py-3 text-ink-soft">{p.recorded_by_name ?? "Member, from their phone"}</td>
    </tr>
  );
}
