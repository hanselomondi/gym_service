import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Skeleton } from "@/components/app/skeleton";
import { cn } from "@/components/ui/cn";
import { Card, EmptyState, Eyebrow, Heading, Initials, KeyValue } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { StatusPill } from "@/components/ui/status-pill";
import {
  api,
  type Eligibility,
  type GymMembership,
  type Payment,
  type Plan,
  type Problem,
  type Subscription,
} from "@/lib/api";
import { type Role, ROLE_LABEL } from "@/lib/onboarding";
import { getMe } from "@/lib/session";

import { InvitationPanel } from "./invitation-panel";
import { MembershipPanel } from "./membership-panel";
import { OnboardDialog } from "./onboard-dialog";
import { TransitionButtons } from "./transition-buttons";

export const metadata: Metadata = { title: "People" };

const ROLE_TABS = [
  { value: "", label: "All" },
  { value: "client", label: "Members" },
  { value: "instructor", label: "Instructors" },
  { value: "staff", label: "Staff" },
  { value: "admin", label: "Admins" },
] as const;

function roleFrom(value: unknown): Role | "" {
  return ROLE_TABS.some((t) => t.value === value) ? (value as Role | "") : "";
}

function roleLabel(role: string): string {
  return ROLE_LABEL[role as Role] ?? role;
}

/**
 * Everyone in the gym. Each row opens a detail panel (?person=<id>) with their contact
 * details, their set-password link if they haven't activated, and the status changes the
 * API allows. "Onboard person" adds someone.
 */
export default function PeoplePage({ params, searchParams }: PageProps<"/g/[slug]/admin/people">) {
  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-2.5">
          <Eyebrow>Everyone in this gym</Eyebrow>
          <Heading as="h1" size="page">
            People
          </Heading>
        </div>
        <Suspense fallback={null}>
          <OnboardButton params={params} searchParams={searchParams} />
        </Suspense>
      </div>
      <Suspense fallback={<Skeleton lines={6} />}>
        <People params={params} searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function OnboardButton({
  params,
  searchParams,
}: Pick<PageProps<"/g/[slug]/admin/people">, "params" | "searchParams">) {
  const [{ slug }, query, me] = await Promise.all([params, searchParams, getMe()]);
  const gymName = me?.gyms.find((g) => g.gym_slug === slug)?.gym_name ?? slug;
  // Onboarding from the Instructors tab suggests the instructor role, and so on.
  const defaultRole = roleFrom(query.role) || "client";
  // "Onboard as member" on a visit request lands here with ?from_visit=<id>.
  const visitId = typeof query.from_visit === "string" ? query.from_visit : null;
  const visit = visitId
    ? (
        await (
          await api(slug)
        ).GET("/api/v1/visit-requests/{id}/", {
          params: { path: { id: visitId } },
        })
      ).data
    : undefined;
  const fromVisit =
    visit && visit.state !== "joined" && visit.state !== "declined" ? visit : undefined;
  return (
    <OnboardDialog
      // A new visit means a fresh form.
      key={fromVisit?.id ?? "new"}
      slug={slug}
      gymName={gymName}
      defaultRole={fromVisit ? "client" : defaultRole}
      initiallyOpen={query.onboard === "1"}
      fromVisit={
        fromVisit && {
          id: fromVisit.id,
          name: fromVisit.name,
          phone_number: fromVisit.phone_number,
        }
      }
    />
  );
}

async function People({
  params,
  searchParams,
}: Pick<PageProps<"/g/[slug]/admin/people">, "params" | "searchParams">) {
  const { slug } = await params;
  const query = await searchParams;
  const role = roleFrom(query.role);
  const personId = typeof query.person === "string" ? query.person : null;

  const client = await api(slug);
  const [list, detail, me, membership] = await Promise.all([
    client.GET("/api/v1/memberships/", {
      params: { query: { page_size: 200, ...(role ? { role } : {}) } },
    }),
    personId
      ? client.GET("/api/v1/memberships/{id}/", { params: { path: { id: personId } } })
      : Promise.resolve(null),
    getMe(),
    personId ? loadMembership(client, personId) : Promise.resolve(null),
  ]);

  if (list.error) return <ProblemNotice problem={list.error as Problem} />;
  const people = list.data.results;
  const selected = detail?.data ?? null;
  const gymName = me?.gyms.find((g) => g.gym_slug === slug)?.gym_name ?? slug;
  const hrefFor = (next: { role?: string; person?: string | null }) => {
    const sp = new URLSearchParams();
    const r = next.role ?? role;
    if (r) sp.set("role", r);
    if (next.person) sp.set("person", next.person);
    const qs = sp.toString();
    return `/admin/people${qs ? `?${qs}` : ""}`;
  };

  return (
    <div className="flex flex-wrap items-start gap-6">
      <Card className="flex min-w-0 flex-[999_1_560px] flex-col gap-4 px-6 py-5.5">
        <nav aria-label="Filter by role" className="flex flex-wrap gap-1.5">
          {ROLE_TABS.map((tab) => {
            const current = tab.value === role;
            return (
              <Link
                key={tab.value}
                href={hrefFor({ role: tab.value, person: null })}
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

        {people.length === 0 ? (
          <EmptyState title="Nobody here yet">
            Use Onboard person to add someone. They get a link to set their password.
          </EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <ul className="m-0 min-w-[560px] list-none p-0">
              <li
                aria-hidden="true"
                className="grid grid-cols-[minmax(200px,1.6fr)_120px_130px_24px] gap-3.5 border-b border-line px-2 py-2.5 eyebrow"
              >
                <span>Name</span>
                <span>Role</span>
                <span>Status</span>
                <span />
              </li>
              {people.map((person) => (
                <li key={person.id}>
                  <PersonRow
                    person={person}
                    href={hrefFor({ person: person.id })}
                    selected={person.id === selected?.id}
                  />
                </li>
              ))}
            </ul>
          </div>
        )}
      </Card>

      {selected ? (
        <PersonDetail
          slug={slug}
          gymName={gymName}
          person={selected}
          closeHref={hrefFor({ person: null })}
          membership={membership}
        />
      ) : (
        personId && <ProblemNotice problem={(detail?.error as Problem) ?? null} />
      )}
    </div>
  );
}

type ApiClient = Awaited<ReturnType<typeof api>>;
type MembershipData = {
  subscription: Subscription | null;
  eligibilities: Eligibility[];
  plans: Plan[];
  payments: Payment[];
} | null;

/** The person's open subscription, its payments, their student proof and the active plans. */
async function loadMembership(client: ApiClient, personId: string): Promise<MembershipData> {
  const [subs, proofs, plans, payments] = await Promise.all([
    client.GET("/api/v1/subscriptions/", { params: { query: { member: personId } } }),
    client.GET("/api/v1/eligibilities/", { params: { query: { member: personId } } }),
    client.GET("/api/v1/plans/", { params: { query: { state: "active", page_size: 200 } } }),
    client.GET("/api/v1/payments/", { params: { query: { member: personId, page_size: 10 } } }),
  ]);
  if (subs.error || proofs.error || plans.error || payments.error) return null;
  const subscription = subs.data.results.find((s) => s.state !== "cancelled") ?? null;
  return {
    subscription,
    eligibilities: proofs.data.results,
    plans: plans.data.results,
    // Only this membership's payments; a cancelled one's stay in its history.
    payments: payments.data.results.filter((p) => p.subscription === subscription?.id),
  };
}

function fullName(person: GymMembership): string {
  return (
    [person.user.first_name, person.user.last_name].filter(Boolean).join(" ") ||
    person.user.email ||
    "Unnamed"
  );
}

function PersonRow({
  person,
  href,
  selected,
}: {
  person: GymMembership;
  href: string;
  selected: boolean;
}) {
  const name = fullName(person);
  return (
    <Link
      href={href}
      scroll={false}
      aria-current={selected ? "true" : undefined}
      className={cn(
        "grid grid-cols-[minmax(200px,1.6fr)_120px_130px_24px] items-center gap-3.5 rounded-[10px] border-b border-line px-2 py-3.5 text-sm",
        selected ? "bg-lime-deep" : "hover:bg-surface-raised",
      )}
    >
      <span className="flex min-w-0 items-center gap-3">
        <Initials name={name} />
        <span className="flex min-w-0 flex-col">
          <span className="truncate">{name}</span>
          <span className="truncate font-mono text-xs text-faint">
            {person.user.phone_number || person.user.email}
          </span>
        </span>
      </span>
      <span className="text-ink-soft">{roleLabel(person.role)}</span>
      <span>
        <StatusPill state={person.state} />
      </span>
      <svg
        width="18"
        height="18"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        aria-hidden="true"
        className="text-muted"
      >
        <path d="M9 6l6 6-6 6" />
      </svg>
    </Link>
  );
}

function PersonDetail({
  slug,
  gymName,
  person,
  closeHref,
  membership,
}: {
  slug: string;
  gymName: string;
  person: GymMembership;
  closeHref: string;
  membership: MembershipData;
}) {
  const name = fullName(person);
  const since = new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(new Date(person.created_at));
  return (
    <Card
      role="region"
      aria-label={`Details for ${name}`}
      className="flex min-w-0 flex-[1_1_340px] flex-col gap-5 border-lime-edge p-6.5"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-3.5">
          <Initials name={name} size="lg" />
          <div className="flex flex-col gap-1.5">
            <h2 className="m-0 display text-2xl">{name}</h2>
            <StatusPill state={person.state} className="self-start" />
          </div>
        </div>
        <Link
          href={closeHref}
          scroll={false}
          className="inline-flex min-h-9 items-center rounded-full border border-line-strong px-3 text-xs text-ink-soft hover:border-lime hover:text-lime"
        >
          Close
        </Link>
      </div>
      <section className="flex flex-col gap-2.5">
        <span className="eyebrow">Contact</span>
        <KeyValue
          items={[
            [
              "Phone",
              person.user.phone_number ? (
                <span className="font-mono">{person.user.phone_number}</span>
              ) : (
                "—"
              ),
            ],
            ["Email", person.user.email || "—"],
          ]}
        />
      </section>
      <section className="flex flex-col gap-2.5 border-t border-line pt-4">
        <span className="eyebrow">In this gym</span>
        <KeyValue
          items={[
            ["Role", roleLabel(person.role)],
            ["Added", since],
          ]}
        />
      </section>
      {membership && (
        <MembershipPanel
          slug={slug}
          memberId={person.id}
          firstName={person.user.first_name || name}
          memberState={person.state}
          subscription={membership.subscription}
          eligibilities={membership.eligibilities}
          plans={membership.plans}
          payments={membership.payments}
        />
      )}
      {person.state === "invited" && (
        <InvitationPanel
          slug={slug}
          membershipId={person.id}
          firstName={person.user.first_name || name}
          phone={person.user.phone_number}
          email={person.user.email}
          invitation={person.invitation}
        />
      )}
      <section className="flex flex-col gap-3 border-t border-line pt-4.5">
        <span className="eyebrow">Actions</span>
        <TransitionButtons
          slug={slug}
          gymName={gymName}
          membershipId={person.id}
          personName={name}
          available={person.available_transitions}
        />
        <span className="eyebrow">Changes are logged with your name</span>
      </section>
    </Card>
  );
}
