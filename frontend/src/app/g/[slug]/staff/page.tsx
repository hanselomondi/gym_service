import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { ScheduleLegend, WeekGrid } from "@/components/app/schedule/week-grid";
import { Skeleton } from "@/components/app/skeleton";
import { buttonClasses } from "@/components/ui/button";
import { Card, EmptyState, Eyebrow, Heading } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { api, type Problem } from "@/lib/api";
import {
  addDays,
  nextClass,
  scheduledHours,
  weekDays,
  weekFrom,
  weekLabel,
  weekStart,
  whenLabel,
} from "@/lib/schedule";
import { gymToday } from "@/lib/subscriptions";

export const metadata: Metadata = { title: "My week" };

/**
 * Instructor and staff home: their own classes and shifts for the week, the next class
 * they teach and the hours they're booked for. Read-only: the admin makes changes.
 */
export default function StaffHome({ params, searchParams }: PageProps<"/g/[slug]/staff">) {
  return (
    <Suspense fallback={<Skeleton lines={8} />}>
      <MyWeek params={params} searchParams={searchParams} />
    </Suspense>
  );
}

async function MyWeek({
  params,
  searchParams,
}: Pick<PageProps<"/g/[slug]/staff">, "params" | "searchParams">) {
  const [{ slug }, query] = await Promise.all([params, searchParams]);
  const today = gymToday();
  const start = weekFrom(query.week, today);
  const days = weekDays(start);
  const client = await api(slug);
  // The API returns only the signed-in person's own classes and shifts.
  const { data: items, error } = await client.GET("/api/v1/schedule/", {
    params: { query: { start, end: days[6] } },
  });

  const header = (
    <div className="flex flex-col gap-2.5">
      <Eyebrow>{weekLabel(start)}</Eyebrow>
      <Heading as="h1" size="page">
        My week
      </Heading>
    </div>
  );
  if (error || !items) {
    return (
      <>
        {header}
        <ProblemNotice problem={error as Problem} />
      </>
    );
  }

  const thisWeek = weekStart(today);
  const weekHref = (week: string) => `/staff${week === thisWeek ? "" : `?week=${week}`}`;
  const next = nextClass(items);
  const teaches = items.some((i) => i.kind === "class");

  return (
    <>
      {header}
      {items.length > 0 && (
        <div className="grid grid-cols-[repeat(auto-fit,minmax(260px,1fr))] gap-5">
          {teaches && (
            <Card className="flex flex-col gap-2 p-6">
              <Eyebrow>Next class</Eyebrow>
              {next ? (
                <>
                  <span className="display text-[26px]">{next.name}</span>
                  <span className="text-sm text-ink-soft">{whenLabel(next)}</span>
                </>
              ) : (
                <span className="text-sm text-muted">No more classes this week.</span>
              )}
            </Card>
          )}
          <Card className="flex flex-col gap-2 p-6">
            <Eyebrow>Hours scheduled</Eyebrow>
            <span className="display text-[26px]">{scheduledHours(items)}</span>
            <span className="text-sm text-muted">
              Scheduled. A class during your own shift counts once.
            </span>
          </Card>
        </div>
      )}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <nav aria-label="Week" className="flex flex-wrap gap-2">
          <Link href={weekHref(addDays(start, -7))} className={buttonClasses("quiet")}>
            ← Previous week
          </Link>
          {start !== thisWeek && (
            <Link href={weekHref(thisWeek)} className={buttonClasses("quiet")}>
              This week
            </Link>
          )}
          <Link href={weekHref(addDays(start, 7))} className={buttonClasses("quiet")}>
            Next week →
          </Link>
        </nav>
        {items.length > 0 && <ScheduleLegend />}
      </div>
      {items.length === 0 ? (
        <Card className="p-8">
          <EmptyState title="Nothing this week">
            When the gym admin books you for classes or shifts, they show here.
          </EmptyState>
        </Card>
      ) : (
        <WeekGrid days={days} today={today} items={items} who="You" />
      )}
    </>
  );
}
