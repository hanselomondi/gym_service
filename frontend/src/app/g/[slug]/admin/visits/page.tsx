import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Skeleton } from "@/components/app/skeleton";
import { cn } from "@/components/ui/cn";
import { Card, EmptyState, Eyebrow, Heading } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { api, type Problem, type VisitSummary } from "@/lib/api";
import { getMe } from "@/lib/session";
import { conversionNote } from "@/lib/visits";

import { VisitCard } from "./visit-card";

export const metadata: Metadata = { title: "Visit requests" };

const TABS = [
  { key: "new", label: "New", count: (s: VisitSummary) => s.new },
  { key: "booked", label: "Booked", count: (s: VisitSummary) => s.confirmed },
  { key: "visited", label: "Visited", count: (s: VisitSummary) => s.visited },
  { key: "closed", label: "Closed", count: (s: VisitSummary) => s.closed },
] as const;
type Tab = (typeof TABS)[number]["key"];

const EMPTY: Record<Tab, string> = {
  new: "Nothing waiting. New requests from your public site show up here.",
  booked: "No visits booked. Confirm a new request to book one.",
  visited: "Nobody has visited yet. Mark booked visits once they come in.",
  closed: "Joined, declined, no-show and expired requests end up here.",
};

/**
 * Requests to visit from the gym's public site. Admins confirm a time (the visitor gets an
 * SMS), decline, then record whether the visitor came.
 */
export default function VisitsPage({ params, searchParams }: PageProps<"/g/[slug]/admin/visits">) {
  return (
    <>
      <div className="flex flex-col gap-2.5">
        <Eyebrow>From your public site</Eyebrow>
        <Heading as="h1" size="page">
          Visit requests
        </Heading>
      </div>
      <Suspense fallback={<Skeleton lines={6} />}>
        <Visits params={params} searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Visits({
  params,
  searchParams,
}: Pick<PageProps<"/g/[slug]/admin/visits">, "params" | "searchParams">) {
  const [{ slug }, query, me] = await Promise.all([params, searchParams, getMe()]);
  const tab: Tab = TABS.find((t) => t.key === query.tab)?.key ?? "new";
  const cursor = typeof query.cursor === "string" ? query.cursor : undefined;
  const client = await api(slug);
  const [list, summary] = await Promise.all([
    client.GET("/api/v1/visit-requests/", {
      params: { query: { tab, page_size: 50, ...(cursor ? { cursor } : {}) } },
    }),
    client.GET("/api/v1/visit-requests/summary/"),
  ]);
  if (list.error) return <ProblemNotice problem={list.error as Problem} />;
  const gymName = me?.gyms.find((g) => g.gym_slug === slug)?.gym_name ?? slug;
  const next = list.data.next ? new URL(list.data.next).searchParams.get("cursor") : null;
  const hrefFor = (t: Tab, c?: string) =>
    `/admin/visits?tab=${t}${c ? `&cursor=${encodeURIComponent(c)}` : ""}`;

  return (
    <>
      {summary.data && <Numbers summary={summary.data} />}
      <Card className="flex min-w-0 flex-col gap-4 px-6 py-5.5 max-sm:px-4">
        <nav aria-label="Visit requests by state" className="flex flex-wrap gap-1.5">
          {TABS.map((t) => (
            <Link
              key={t.key}
              href={hrefFor(t.key)}
              aria-current={t.key === tab ? "page" : undefined}
              className={cn(
                "inline-flex min-h-10 items-center rounded-full border-[1.5px] px-4 text-[13px] font-semibold",
                t.key === tab
                  ? "border-lime bg-lime text-on-lime hover:text-on-lime"
                  : "border-line-strong text-ink-soft hover:border-lime hover:text-lime",
              )}
            >
              {t.label}
              {summary.data ? ` · ${t.count(summary.data)}` : ""}
            </Link>
          ))}
        </nav>
        {list.data.results.length === 0 ? (
          <EmptyState title="Nothing here right now">{EMPTY[tab]}</EmptyState>
        ) : (
          <ul className="m-0 flex list-none flex-col gap-3 p-0">
            {list.data.results.map((visit) => (
              <li key={visit.id}>
                <VisitCard slug={slug} gymName={gymName} visit={visit} />
              </li>
            ))}
          </ul>
        )}
        <div className="flex flex-wrap items-center justify-between gap-4 text-sm">
          <p className="m-0 text-muted">
            Confirming sends the visitor an SMS with the time and address. Requests nobody answers
            close after their day.
          </p>
          {cursor && (
            <Link href={hrefFor(tab)} className="text-lime hover:text-lime-hover">
              Back to the start
            </Link>
          )}
          {next && (
            <Link href={hrefFor(tab, next)} className="text-lime hover:text-lime-hover">
              More
            </Link>
          )}
        </div>
      </Card>
    </>
  );
}

function Numbers({ summary }: { summary: VisitSummary }) {
  const cards = [
    {
      label: "Waiting for you",
      value: summary.new,
      note:
        summary.waiting_over_a_day > 0
          ? `${summary.waiting_over_a_day} waiting over a day`
          : "Reply within a day to keep them keen",
      tone: "text-amber",
    },
    {
      label: "Visits booked",
      value: summary.confirmed,
      note: "Confirmed, not yet visited",
      tone: "",
    },
    {
      label: "Joined after a visit · 30 days",
      value: `${summary.joined_after_visit_last_30_days} / ${summary.came_last_30_days}`,
      note: conversionNote(summary),
      tone: "text-lime",
    },
  ];
  return (
    <section
      aria-label="Visit numbers"
      className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-4"
    >
      {cards.map((card) => (
        <Card key={card.label} className="flex flex-col gap-2 px-6 py-5">
          <span className="eyebrow">{card.label}</span>
          <span className={cn("display text-[40px] leading-none", card.tone)}>{card.value}</span>
          <span className="text-[13px] text-muted">{card.note}</span>
        </Card>
      ))}
    </section>
  );
}
