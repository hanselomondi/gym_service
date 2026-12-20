import type { Metadata } from "next";
import { Suspense } from "react";

import { Timetable } from "@/components/app/schedule/timetable";
import { Skeleton } from "@/components/app/skeleton";
import { Card, EmptyState, Eyebrow, Heading } from "@/components/ui/primitives";
import { publicApi } from "@/lib/api";
import { weekDays, weekLabel } from "@/lib/schedule";
import { gymToday } from "@/lib/subscriptions";

export const metadata: Metadata = { title: "Classes" };

/** The member's Classes tab: the next seven days of classes, a day at a time. No booking. */
export default function ClassesPage({ params }: PageProps<"/g/[slug]/me/classes">) {
  return (
    <Suspense fallback={<Skeleton lines={6} />}>
      <Classes params={params} />
    </Suspense>
  );
}

async function Classes({ params }: Pick<PageProps<"/g/[slug]/me/classes">, "params">) {
  const { slug } = await params;
  const { data } = await publicApi().GET("/api/v1/public/gyms/{slug}/timetable/", {
    params: { path: { slug } },
  });
  const today = gymToday();
  const start = data?.start ?? today;
  return (
    <>
      <div className="flex flex-col gap-2.5">
        <Eyebrow>{weekLabel(start)}</Eyebrow>
        <Heading as="h1" size="page">
          Classes
        </Heading>
        <p className="m-0 text-muted">
          Every class is included in your plan. No booking needed: just turn up.
        </p>
      </div>
      {data && data.classes.length > 0 ? (
        <Timetable days={weekDays(start)} today={today} classes={data.classes} />
      ) : (
        <Card className="p-8">
          <EmptyState title="No classes this week">
            When the gym adds classes, they show here with the time and coach.
          </EmptyState>
        </Card>
      )}
    </>
  );
}
