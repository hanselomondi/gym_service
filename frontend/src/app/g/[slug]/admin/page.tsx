import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Skeleton } from "@/components/app/skeleton";
import { Card, Eyebrow, Heading } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { api, type Problem } from "@/lib/api";
import { getMe } from "@/lib/session";

export const metadata: Metadata = { title: "Dashboard" };

/**
 * Admin home. It greets the admin, flags visit requests waiting for an answer and
 * summarises the people in the gym; revenue and the other reports join it as their APIs
 * land (slice 1e and phase F3).
 */
export default function AdminHome({ params }: PageProps<"/g/[slug]/admin">) {
  return (
    <Suspense fallback={<Skeleton lines={2} />}>
      <Dashboard params={params} />
    </Suspense>
  );
}

const roles = [
  ["client", "Members"],
  ["instructor", "Instructors"],
  ["staff", "Staff"],
  ["admin", "Admins"],
] as const;

async function Dashboard({ params }: { params: PageProps<"/g/[slug]/admin">["params"] }) {
  const { slug } = await params;
  const me = await getMe();
  const client = await api(slug);
  const [{ data, error }, visits] = await Promise.all([
    client.GET("/api/v1/memberships/", { params: { query: { page_size: 200 } } }),
    client.GET("/api/v1/visit-requests/summary/"),
  ]);
  const waiting = visits.data?.new ?? 0;
  const waitingLong = visits.data?.waiting_over_a_day ?? 0;
  const people = data?.results ?? [];
  const active = people.filter((p) => p.state === "active");
  const today = new Intl.DateTimeFormat("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "Africa/Nairobi",
  }).format(new Date());

  return (
    <>
      <div className="flex flex-col gap-2.5">
        <Eyebrow>{today}</Eyebrow>
        <Heading as="h1" size="page">
          {greeting()},
          <br />
          <span className="text-lime">{me?.first_name || me?.username}</span>
        </Heading>
      </div>

      {waiting > 0 && (
        <Card className="flex flex-wrap items-center justify-between gap-4 border-amber-edge bg-amber-deep px-6 py-4.5">
          <p className="m-0 text-[15px]">
            <span className="font-semibold text-amber">
              {waiting} visit request{waiting === 1 ? "" : "s"}
            </span>{" "}
            waiting for an answer
            {waitingLong > 0 &&
              (waitingLong === waiting ? ", over a day old" : `, ${waitingLong} for over a day`)}
            .
          </p>
          <Link
            href="/admin/visits"
            className="text-sm font-semibold text-lime hover:text-lime-hover"
          >
            Visit requests →
          </Link>
        </Card>
      )}

      {error ? (
        <ProblemNotice problem={error as Problem} />
      ) : (
        <section aria-labelledby="people-heading" className="flex flex-col gap-4">
          <div className="flex items-baseline justify-between gap-4">
            <h2 id="people-heading" className="m-0 display text-[22px]">
              People
            </h2>
            <Link
              href="/admin/people"
              className="text-sm font-semibold text-lime hover:text-lime-hover"
            >
              See everyone →
            </Link>
          </div>
          <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-4">
            {roles.map(([role, label]) => {
              const count = active.filter((p) => p.role === role).length;
              return (
                <Link key={role} href={`/admin/people?role=${role}`} className="group">
                  <Card className="flex flex-col gap-2.5 p-5.5 group-hover:border-line-strong">
                    <span className="eyebrow">{label}</span>
                    <span className="display text-[46px] tabular-nums">{count}</span>
                    <span className="text-[13px] text-muted">active</span>
                  </Card>
                </Link>
              );
            })}
          </div>
          {people.some((p) => p.state === "invited") && (
            <p className="m-0 text-sm text-muted">
              {people.filter((p) => p.state === "invited").length} invited and not yet activated.
            </p>
          )}
        </section>
      )}
    </>
  );
}

function greeting(): string {
  const hour = Number(
    new Intl.DateTimeFormat("en-GB", {
      hour: "numeric",
      hour12: false,
      timeZone: "Africa/Nairobi",
    }).format(new Date()),
  );
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}
