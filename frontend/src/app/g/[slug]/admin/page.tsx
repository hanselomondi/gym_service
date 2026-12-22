import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { Suspense } from "react";

import { Skeleton } from "@/components/app/skeleton";
import { ButtonLink } from "@/components/ui/button";
import { cn } from "@/components/ui/cn";
import { Card, Eyebrow, Heading } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { api, type Problem } from "@/lib/api";
import {
  changeSinceLastMonth,
  compactKes,
  type Dashboard,
  monthLong,
  monthShort,
  plural,
  revenueNote,
} from "@/lib/dashboard";
import { getMe } from "@/lib/session";

import { BarChart } from "./bar-chart";
import { SignupsChart } from "./signups-chart";

export const metadata: Metadata = { title: "Dashboard" };

const REVENUE_SERIES = [
  { key: "mpesa", name: "M-Pesa", colour: "var(--color-chart-1)" },
  { key: "cash", name: "Cash", colour: "var(--color-chart-2)" },
];

/**
 * Admin home: headline numbers, revenue, active memberships by plan, new sign-ups, and the
 * things that need an admin today. All figures come from GET /dashboard/, in gym time.
 */
export default function AdminHome({ params }: PageProps<"/g/[slug]/admin">) {
  return (
    <Suspense fallback={<Skeleton lines={4} />}>
      <DashboardView params={params} />
    </Suspense>
  );
}

async function DashboardView({ params }: { params: PageProps<"/g/[slug]/admin">["params"] }) {
  const { slug } = await params;
  const [me, client] = await Promise.all([getMe(), api(slug)]);
  const { data, error } = await client.GET("/api/v1/dashboard/");
  const today = new Intl.DateTimeFormat("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "Africa/Nairobi",
  }).format(new Date());

  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-2.5">
          <Eyebrow>{today}</Eyebrow>
          <Heading as="h1" size="page">
            {greeting()},
            <br />
            <span className="text-lime">{me?.first_name || me?.username}</span>
          </Heading>
        </div>
        <ButtonLink href="/admin/people?onboard=1">+ Onboard person</ButtonLink>
      </div>
      {error || !data ? <ProblemNotice problem={error as Problem} /> : <Figures data={data} />}
    </>
  );
}

function Figures({ data }: { data: Dashboard }) {
  const thisMonth = data.revenue_by_month.at(-1);
  const revenueNow = thisMonth ? thisMonth.mpesa_kes + thisMonth.cash_kes : 0;
  return (
    <>
      <section
        aria-label="Headline numbers"
        className="grid grid-cols-[repeat(auto-fit,minmax(210px,1fr))] gap-4"
      >
        <Kpi
          label="All-time sign-ups"
          value={data.signups_total}
          note={`${data.signups_this_month} this month · counted at first payment`}
        />
        <Kpi
          label="Active memberships"
          value={data.active_total}
          note={changeSinceLastMonth(data.active_total, data.active_a_month_ago)}
          valueClass="text-lime"
        />
        <Kpi
          label={`Revenue · ${thisMonth ? monthLong(thisMonth.month).split(" ")[0] : ""}`}
          value={compactKes(revenueNow)}
          note={revenueNote(thisMonth?.mpesa_kes ?? 0, thisMonth?.cash_kes ?? 0)}
        />
        <Kpi
          label="Expiring in 7 days"
          value={data.expiring_soon}
          note={data.expiring_soon ? "Remind them to renew" : "Nobody this week"}
          valueClass={data.expiring_soon ? "text-amber" : undefined}
        />
      </section>

      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,420px),1fr))] gap-4">
        <Panel title="Monthly revenue" note="KES, paid payments by the month they were paid">
          <BarChart
            caption="Monthly revenue in KES, M-Pesa and cash"
            series={REVENUE_SERIES}
            bars={data.revenue_by_month.map((m) => ({
              key: m.month,
              label: monthShort(m.month),
              long: monthLong(m.month),
              values: { mpesa: m.mpesa_kes, cash: m.cash_kes },
            }))}
            format="kes"
          />
        </Panel>
        <Panel title="Active by plan" note="A family membership counts once.">
          <ActiveByPlan data={data} />
        </Panel>
        <Panel title="New sign-ups" note="Members counted on the day of their first payment">
          <SignupsChart
            byScale={{
              week: data.signups_by_week,
              month: data.signups_by_month,
              year: data.signups_by_year,
            }}
          />
        </Panel>
        <Panel title="Needs attention">
          <Attention data={data} />
        </Panel>
      </div>
    </>
  );
}

function Kpi({
  label,
  value,
  note,
  valueClass,
}: {
  label: string;
  value: ReactNode;
  note: string;
  valueClass?: string;
}) {
  return (
    <Card className="flex flex-col gap-2.5 p-5.5">
      <span className="eyebrow">{label}</span>
      <span className={cn("display text-[46px] leading-none tabular-nums", valueClass)}>
        {value}
      </span>
      <span className="text-[13px] text-muted">{note}</span>
    </Card>
  );
}

function Panel({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  const id = `panel-${title.toLowerCase().replace(/\W+/g, "-")}`;
  return (
    <Card role="region" aria-labelledby={id} className="flex min-w-0 flex-col gap-4 px-6 py-5.5">
      <div className="flex flex-col gap-1">
        <h2 id={id} className="m-0 display text-[20px]">
          {title}
        </h2>
        {note && <p className="m-0 text-[13px] text-muted">{note}</p>}
      </div>
      {children}
    </Card>
  );
}

/** Horizontal bars, one per plan category, labelled directly (one series: no legend). */
function ActiveByPlan({ data }: { data: Dashboard }) {
  const rows = data.active_by_plan;
  if (!rows.length) {
    return (
      <p className="m-0 text-sm text-muted">
        No active memberships yet. They show here once members pay.
      </p>
    );
  }
  const most = Math.max(...rows.map((r) => r.memberships));
  return (
    <ul className="m-0 flex list-none flex-col gap-3.5 p-0">
      {rows.map((row) => (
        <li key={row.category} className="flex flex-col gap-1.5">
          <span className="flex justify-between gap-3 text-sm">
            <span className="text-ink-soft">
              {row.name}
              {row.people > row.memberships && (
                <span className="text-muted"> · {plural(row.people, "person", "people")}</span>
              )}
            </span>
            <span className="font-mono text-ink tabular-nums">{row.memberships}</span>
          </span>
          <span aria-hidden="true" className="block h-2.5 rounded-[4px] bg-field">
            <span
              className="block h-full rounded-[4px]"
              style={{
                width: `${Math.max(2, (row.memberships / most) * 100)}%`,
                background: "var(--color-chart-1)",
              }}
            />
          </span>
        </li>
      ))}
    </ul>
  );
}

function Attention({ data }: { data: Dashboard }) {
  const a = data.attention;
  const items: Array<{
    key: string;
    text: ReactNode;
    href: string;
    link: string;
    urgent: boolean;
  }> = [];
  if (a.visits_waiting) {
    items.push({
      key: "visits",
      text: (
        <>
          {plural(a.visits_waiting, "visit request")} waiting
          {a.visits_waiting_over_a_day > 0 &&
            (a.visits_waiting_over_a_day === a.visits_waiting
              ? ", over a day old"
              : `, ${a.visits_waiting_over_a_day} for over a day`)}
        </>
      ),
      href: "/admin/visits",
      link: "Visit requests",
      urgent: a.visits_waiting_over_a_day > 0,
    });
  }
  if (a.prompts_stuck) {
    items.push({
      key: "payments",
      text: (
        <>
          {plural(a.prompts_stuck, "M-Pesa prompt")} still unanswered after 3 minutes. Check them
          with M-Pesa.
        </>
      ),
      href: "/admin/payments",
      link: "Payments",
      urgent: true,
    });
  }
  if (a.refunds_to_send) {
    items.push({
      key: "refunds",
      text: <>{plural(a.refunds_to_send, "event refund")} to send back</>,
      href: "/admin/events",
      link: "Events",
      urgent: true,
    });
  }
  if (a.equipment_out_of_service) {
    items.push({
      key: "equipment",
      text: <>{plural(a.equipment_out_of_service, "piece")} of equipment out of service</>,
      href: "/admin/inventory",
      link: "Inventory",
      urgent: false,
    });
  }
  if (a.stock_to_reorder) {
    items.push({
      key: "stock",
      text: <>{plural(a.stock_to_reorder, "stock item")} to reorder</>,
      href: "/admin/inventory?tab=stock",
      link: "Stock",
      urgent: false,
    });
  }
  if (a.expiring_soon) {
    items.push({
      key: "expiring",
      text: <>{plural(a.expiring_soon, "membership")} ending within 7 days</>,
      href: "/admin/people?role=client",
      link: "Members",
      urgent: false,
    });
  }
  const came = data.visits_came_last_30_days;

  return (
    <div className="flex flex-col gap-4">
      {items.length === 0 ? (
        <p className="m-0 text-sm text-muted">Nothing waiting. All caught up.</p>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-2.5 p-0">
          {items.map((item) => (
            <li
              key={item.key}
              className={cn(
                "flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3 text-sm",
                item.urgent ? "border-amber-edge bg-amber-deep" : "border-line bg-field",
              )}
            >
              <span>{item.text}</span>
              <Link href={item.href} className="font-semibold text-lime hover:text-lime-hover">
                {item.link} →
              </Link>
            </li>
          ))}
        </ul>
      )}
      <p className="m-0 border-t border-line pt-3.5 text-[13px] text-muted">
        {came
          ? `${data.visits_joined_last_30_days} of ${plural(came, "visitor")} in the last 30 days became members.`
          : "No visits in the last 30 days."}{" "}
        <Link href="/admin/visits" className="font-semibold text-lime hover:text-lime-hover">
          Visit requests →
        </Link>
      </p>
    </div>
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
