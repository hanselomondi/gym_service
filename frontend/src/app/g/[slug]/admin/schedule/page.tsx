import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import {
  BlockFace,
  blockClasses,
  ScheduleLegend,
  WeekGrid,
} from "@/components/app/schedule/week-grid";
import { Skeleton } from "@/components/app/skeleton";
import { buttonClasses } from "@/components/ui/button";
import { Card, Eyebrow, Heading } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { api, type Problem } from "@/lib/api";
import { addDays, gymDay, weekDays, weekFrom, weekLabel, weekStart } from "@/lib/schedule";
import { gymToday } from "@/lib/subscriptions";

import { ClassTypes } from "./class-types";
import { AddItemButton, type PersonOption } from "./item-dialog";
import { ItemPanel } from "./item-panel";

export const metadata: Metadata = { title: "Schedule" };

/**
 * The gym's week: classes and staff shifts as seven day columns, with week navigation and
 * "+ Add class or shift". Opening a block shows it with Change / Cancel / Stop repeating.
 * Events starting that week show too, linking to the event.
 * Class types are managed underneath.
 */
export default function SchedulePage({
  params,
  searchParams,
}: PageProps<"/g/[slug]/admin/schedule">) {
  return (
    <Suspense fallback={<Skeleton lines={8} />}>
      <Schedule params={params} searchParams={searchParams} />
    </Suspense>
  );
}

async function Schedule({
  params,
  searchParams,
}: Pick<PageProps<"/g/[slug]/admin/schedule">, "params" | "searchParams">) {
  const [{ slug }, query] = await Promise.all([params, searchParams]);
  const today = gymToday();
  const start = weekFrom(query.week, today);
  const days = weekDays(start);
  const client = await api(slug);
  const [items, events, types, people] = await Promise.all([
    client.GET("/api/v1/schedule/", { params: { query: { start, end: days[6] } } }),
    client.GET("/api/v1/events/", { params: { query: { start, end: days[6] } } }),
    client.GET("/api/v1/class-types/"),
    client.GET("/api/v1/memberships/", { params: { query: { page_size: 200 } } }),
  ]);

  const header = (extra?: React.ReactNode) => (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="flex flex-col gap-2.5">
        <Eyebrow>{weekLabel(start)}</Eyebrow>
        <Heading as="h1" size="page">
          Schedule
        </Heading>
      </div>
      {extra}
    </div>
  );

  const error = items.error ?? types.error ?? people.error;
  if (error || !items.data || !types.data || !people.data) {
    return (
      <>
        {header()}
        <ProblemNotice problem={error as Problem} />
      </>
    );
  }

  const classTypes = types.data
    .filter((t) => t.state === "active")
    .map((t) => ({ id: t.id, name: t.name, minutes: t.minutes ?? 60 }));
  const bookable: PersonOption[] = people.data.results
    .filter((p) => p.role !== "client" && p.state === "active")
    .map((p) => ({
      id: p.id,
      name: `${p.user.first_name} ${p.user.last_name}`.trim() || p.user.username,
      role: p.role,
    }))
    .sort((a, b) => a.name.localeCompare(b.name));
  // Events that start this week, so nothing gets planned on top of the hike by accident.
  const eventBlocks = (events.data ?? [])
    .filter((e) => e.state !== "draft" && days.includes(gymDay(e.starts_at)))
    .map((e) => ({
      id: e.id,
      kind: "event" as const,
      name: e.title,
      state: e.state,
      starts_at: e.starts_at,
      ends_at: e.ends_at,
      minutes: 0,
      person: { id: "", first_name: "", last_name: "" },
    }));
  // A new one starts on today when this week is shown, otherwise on the week's Monday.
  const defaultDay = days.includes(today) ? today : start;
  const thisWeek = weekStart(today);
  const weekHref = (week: string) => `/admin/schedule${week === thisWeek ? "" : `?week=${week}`}`;

  return (
    <>
      {header(
        <AddItemButton slug={slug} day={defaultDay} classTypes={classTypes} people={bookable} />,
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
        <ScheduleLegend events={eventBlocks.length > 0} />
      </div>
      <WeekGrid
        days={days}
        today={today}
        items={[...items.data, ...eventBlocks]}
        renderBlock={(item) =>
          item.kind === "event" ? (
            <Link href={`/admin/events/${item.id}`} className={blockClasses(item)}>
              <BlockFace item={item} />
            </Link>
          ) : (
            <ItemPanel
              slug={slug}
              item={item}
              today={today}
              classTypes={classTypes}
              people={bookable}
            />
          )
        }
      />
      <p className="m-0 text-sm text-muted">
        Nobody can be booked for two things at once: an overlapping class, or an overlapping shift,
        is refused when it&apos;s saved. A class during the same person&apos;s shift is fine. Weekly
        ones are filled in 12 weeks ahead.
      </p>
      <Card className="p-6.5">
        <ClassTypes slug={slug} classTypes={types.data} />
      </Card>
    </>
  );
}
