import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Wordmark } from "@/components/app/brand";
import { EventCard } from "@/components/app/events/event-card";
import { Timetable } from "@/components/app/schedule/timetable";
import { ButtonAnchor, ButtonLink, buttonClasses } from "@/components/ui/button";
import { Eyebrow, Heading, PhotoPlaceholder } from "@/components/ui/primitives";
import {
  publicApi,
  type PublicEvent,
  type PublicGym,
  type PublicPlan,
  type PublicTimetable,
} from "@/lib/api";
import { lengthLabel, weekDays } from "@/lib/schedule";
import { type DurationUnit, formatKes, gymToday, perDuration } from "@/lib/subscriptions";

import { AreaLink } from "./area-link";
import { VisitForm } from "./visit-form";

export const metadata: Metadata = { title: "Welcome" };

/**
 * A gym's public site. Anyone can open it; sign-up happens at the front desk, so the
 * calls to action are "visit us" and "member login". Programs and the timetable come from
 * the gym's class types and schedule; events from its published events.
 */
export default function GymSitePage({ params }: PageProps<"/g/[slug]">) {
  return (
    <Suspense fallback={<div className="min-h-screen bg-ground" />}>
      <GymSite params={params} />
    </Suspense>
  );
}

async function GymSite({ params }: { params: PageProps<"/g/[slug]">["params"] }) {
  const { slug } = await params;
  const client = publicApi();
  const [{ data: gym }, { data: plans }, { data: timetable }, { data: events }] = await Promise.all(
    [
      client.GET("/api/v1/public/gyms/{slug}/", { params: { path: { slug } } }),
      client.GET("/api/v1/public/gyms/{slug}/plans/", { params: { path: { slug } } }),
      client.GET("/api/v1/public/gyms/{slug}/timetable/", { params: { path: { slug } } }),
      client.GET("/api/v1/public/gyms/{slug}/events/", { params: { path: { slug } } }),
    ],
  );
  if (!gym) notFound();
  const hasClasses = !!timetable && timetable.classes.length > 0;

  return (
    <div className="min-h-screen bg-ground text-ink">
      <Hero gym={gym} hasClasses={hasClasses} hasEvents={!!events?.length} />
      <Strip gym={gym} />
      {timetable && timetable.class_types.length > 0 && <Programs timetable={timetable} />}
      {hasClasses && <ClassTimetable timetable={timetable} />}
      {events && events.length > 0 && <Events events={events} />}
      {plans && plans.length > 0 && <Plans gym={gym} plans={plans} />}
      <Joining />
      <Visit gym={gym} />
    </div>
  );
}

function headerButton(href: string, label: string) {
  return (
    <ButtonAnchor href={href} variant="light">
      <svg
        width="16"
        height="16"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.2"
        strokeLinecap="round"
        aria-hidden="true"
      >
        <circle cx="12" cy="8" r="4" />
        <path d="M4 21a8 8 0 0 1 16 0" />
      </svg>
      {label}
    </ButtonAnchor>
  );
}

function footerLink(href: string, label: string, signedIn: boolean) {
  // A plain link: see ButtonAnchor for why links into sign-in don't use <Link>.
  return (
    <a href={href} className="text-lime hover:text-lime-hover">
      {signedIn ? `Go to ${label}` : "Member and staff login"}
    </a>
  );
}

function Hero({
  gym,
  hasClasses,
  hasEvents,
}: {
  gym: PublicGym;
  hasClasses: boolean;
  hasEvents: boolean;
}) {
  return (
    <PhotoPlaceholder
      label="training floor, low light"
      className="flex min-h-[760px] flex-col justify-between sm:[&>span]:top-24 sm:[&>span]:bottom-auto"
    >
      <div className="absolute inset-0 z-0 bg-[linear-gradient(180deg,rgba(11,12,10,.55)_0%,rgba(11,12,10,0)_30%,rgba(11,12,10,.85)_100%)]" />
      <header className="relative z-20 mx-auto flex w-full max-w-[1320px] flex-wrap items-center justify-between gap-5 px-8 py-7 max-sm:px-4">
        <Wordmark name={gym.name} href="/" className="text-[22px]" />
        <nav aria-label="Main" className="flex flex-wrap gap-8 text-sm font-medium">
          {hasClasses && (
            <a href="#timetable" className="hover:text-lime">
              Timetable
            </a>
          )}
          {hasEvents && (
            <a href="#events" className="hover:text-lime">
              Events
            </a>
          )}
          <a href="#plans" className="hover:text-lime">
            Plans
          </a>
          <a href="#join" className="hover:text-lime">
            How to join
          </a>
          <a href="#visit" className="hover:text-lime">
            Visit us
          </a>
        </nav>
        <div className="flex items-center gap-6">
          <a
            href="#visit"
            className="inline-flex items-center gap-2 font-display text-[13px] font-bold tracking-[0.04em] text-lime uppercase [font-stretch:115%] before:size-[7px] before:rounded-full before:bg-current hover:text-lime-hover"
          >
            Book a visit
          </a>
          {/* Signed in? Straight to your own area instead of "Member login". */}
          <Suspense fallback={headerButton("/enter", "Member login")}>
            <AreaLink slug={gym.slug} render={headerButton} />
          </Suspense>
        </div>
      </header>
      <div className="relative z-20 mx-auto flex w-full max-w-[1320px] flex-col items-center gap-5 px-8 pb-14 text-center max-sm:px-4">
        <Heading as="h1" size="hero" className="text-lime">
          Train at
          <br />
          {gym.name}
        </Heading>
        {gym.tagline && (
          <p className="m-0 max-w-[620px] text-lg leading-relaxed text-[#e4e7da]">{gym.tagline}</p>
        )}
        <div className="flex flex-wrap justify-center gap-3.5">
          <ButtonLink href="#visit" size="lg">
            Book a visit
          </ButtonLink>
          {hasClasses ? (
            <ButtonLink href="#timetable" size="lg" variant="ghost">
              This week&apos;s classes
            </ButtonLink>
          ) : (
            <ButtonLink href="#join" size="lg" variant="ghost">
              How joining works
            </ButtonLink>
          )}
        </div>
      </div>
    </PhotoPlaceholder>
  );
}

function Strip({ gym }: { gym: PublicGym }) {
  const items = [
    gym.opening_hours[0] ? `Open ${gym.opening_hours[0]}` : null,
    "Fingerprint entry",
    "Renew from your phone",
  ].filter(Boolean);
  return (
    <div className="bg-lime text-on-lime">
      <ul className="m-0 mx-auto flex max-w-[1320px] list-none flex-wrap justify-center gap-x-10 gap-y-3 px-8 py-4 font-display text-lg font-black uppercase [font-stretch:125%]">
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

/** The kinds of class the gym runs, from its class types. */
function Programs({ timetable }: { timetable: PublicTimetable }) {
  return (
    <section id="programs" className="scroll-mt-4">
      <div className="mx-auto flex max-w-[1320px] flex-col gap-11 px-8 pt-22 max-sm:px-4">
        <div className="flex flex-col gap-3.5">
          <Eyebrow className="text-lime">Programs</Eyebrow>
          <Heading size="section">Coached classes</Heading>
        </div>
        <div className="grid grid-cols-[repeat(auto-fit,minmax(240px,1fr))] gap-5">
          {timetable.class_types.map((type) => (
            <div
              key={type.id}
              className="flex flex-col gap-3 rounded-[18px] border border-line bg-surface px-6.5 py-7"
            >
              <h3 className="m-0 display text-[26px]">{type.name}</h3>
              {type.description && (
                <p className="m-0 leading-relaxed text-ink-soft">{type.description}</p>
              )}
              <span className="mt-auto font-mono text-[13px] text-muted">
                {lengthLabel(type.minutes ?? 60)}
              </span>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

/** This week's classes, a day at a time. Shifts are never shown. */
function ClassTimetable({ timetable }: { timetable: PublicTimetable }) {
  return (
    <section id="timetable" className="scroll-mt-4">
      <div className="mx-auto flex max-w-[1320px] flex-col gap-9 px-8 pt-22 max-sm:px-4">
        <div className="flex flex-col gap-3.5">
          <Eyebrow className="text-lime">Timetable</Eyebrow>
          <Heading size="section">This week</Heading>
          <p className="m-0 text-muted">Every class is included in membership. Just turn up.</p>
        </div>
        <Timetable
          days={weekDays(timetable.start)}
          today={gymToday()}
          classes={timetable.classes}
        />
      </div>
    </section>
  );
}

/**
 * What's coming up. The featured event leads, with a way in for members and for everyone
 * else; the rest are cards with when, where, price and spots left.
 */
function Events({ events }: { events: PublicEvent[] }) {
  const featured = events.find((e) => e.is_featured);
  const rest = events.filter((e) => e !== featured);
  return (
    <section id="events" className="scroll-mt-4">
      <div className="mx-auto flex max-w-[1320px] flex-col gap-9 px-8 pt-22 max-sm:px-4">
        <div className="flex flex-col gap-3.5">
          <Eyebrow className="text-lime">Events</Eyebrow>
          <Heading size="section">Coming up</Heading>
          <p className="m-0 text-muted">Challenges, hikes and workshops, for members.</p>
        </div>
        {featured && (
          <EventCard event={featured} featured>
            <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
              {/* A plain link: see ButtonAnchor for why links into sign-in don't use <Link>. */}
              <ButtonAnchor href="/me/events">Members: join in the app</ButtonAnchor>
              <a href="#visit" className="text-sm text-lime hover:text-lime-hover">
                Not a member yet? Book a visit
              </a>
            </div>
          </EventCard>
        )}
        {rest.length > 0 && (
          <div className="grid grid-cols-[repeat(auto-fill,minmax(300px,1fr))] gap-5">
            {rest.map((event) => (
              <EventCard key={event.id} event={event}>
                <a href="/me/events" className="mt-auto text-sm text-lime hover:text-lime-hover">
                  Members: register in the app
                </a>
              </EventCard>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}

/** What each plan includes, in plain words. Promises no payment method. */
function planPoints(plan: PublicPlan, ageLimit: number): string[] {
  const seats = plan.max_seats ?? 1;
  return [
    plan.description,
    plan.eligibility === "student"
      ? `Valid student ID, or a national ID if you are under ${ageLimit}`
      : null,
    seats > 1 ? `Up to ${seats} people, one payment` : null,
    plan.eligibility === "student" ? "Moves to a regular plan when your student proof ends" : null,
    "Renew early and keep every day you paid for",
  ].filter((point): point is string => Boolean(point));
}

function Plans({ gym, plans }: { gym: PublicGym; plans: PublicPlan[] }) {
  // The first standard plan is the one most people want; it gets the lime card.
  const featured = plans.find((p) => (p.category ?? "standard") === "standard")?.id;
  return (
    <section id="plans" className="scroll-mt-4">
      <div className="mx-auto flex max-w-[1320px] flex-col gap-11 px-8 py-22 max-sm:px-4">
        <div className="flex flex-col items-center gap-3.5 text-center">
          <Eyebrow className="text-lime">Membership</Eyebrow>
          <Heading size="section" className="text-[clamp(38px,5vw,68px)]">
            One price.
            <br />
            Whole gym.
          </Heading>
        </div>
        <div className="grid grid-cols-[repeat(auto-fit,minmax(280px,1fr))] items-stretch gap-5">
          {plans.map((plan) => {
            const lime = plan.id === featured;
            const unit = plan.duration_unit as DurationUnit;
            return (
              // A plain div, not Card: cn() doesn't merge classes, so Card's bg-surface
              // would win over bg-lime.
              <div
                key={plan.id}
                role="region"
                aria-label={plan.name}
                className={
                  lime
                    ? "flex flex-col gap-5.5 rounded-[18px] border border-lime bg-lime px-7.5 py-8.5 text-on-lime"
                    : "flex flex-col gap-5.5 rounded-[18px] border border-line bg-surface px-7.5 py-8.5"
                }
              >
                <h3 className="m-0 display text-[28px]">{plan.name}</h3>
                <div className="flex flex-col gap-1">
                  <div className="flex items-baseline gap-2">
                    <span className={lime ? "text-[15px]" : "text-[15px] text-muted"}>KES</span>
                    <span className="display text-[clamp(40px,3.4vw,56px)] leading-none">
                      {formatKes(plan.price_kes)}
                    </span>
                  </div>
                  <span className={lime ? "text-sm" : "text-sm text-muted"}>
                    {perDuration(plan.duration_count, unit)}
                  </span>
                </div>
                <ul className="m-0 flex list-none flex-col gap-3 p-0 text-[15px]">
                  {planPoints(plan, gym.student_age_limit ?? 25).map((point) => (
                    <li key={point} className="flex items-start gap-2.5">
                      <svg
                        width="16"
                        height="16"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="2.5"
                        aria-hidden="true"
                        className={lime ? "mt-1 flex-none" : "mt-1 flex-none text-lime"}
                      >
                        <path d="M5 12l5 5L20 7" />
                      </svg>
                      {point}
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </div>
        <p className="m-0 text-center text-[15px] text-muted">
          Plans are set up in person at the front desk.{" "}
          <a href="#visit" className="text-lime hover:text-lime-hover">
            Book a free visit
          </a>{" "}
          and we&apos;ll get you started.
        </p>
      </div>
    </section>
  );
}

const steps = [
  {
    title: "Visit the front desk",
    body: "Tour the floor, pick a plan, and we register your fingerprint for the door.",
    note: "Student or under 25? Bring your student ID or national ID for the student rate.",
  },
  {
    title: "Activate your account",
    body: "We send you a link by SMS or email to set your password and open the member app.",
  },
  {
    title: "Pay and start training",
    body: "Pay for your plan the way that suits you. The front desk will take you through the options.",
  },
];

function Joining() {
  return (
    <section id="join" className="scroll-mt-4 border-y border-line">
      <div className="mx-auto grid max-w-[1320px] grid-cols-[repeat(auto-fit,minmax(260px,1fr))] gap-10 px-8 py-20 max-sm:px-4">
        <div className="flex flex-col gap-3.5">
          <Eyebrow className="text-lime">How joining works</Eyebrow>
          <Heading size="section" className="text-[40px]">
            Three steps.
            <br />
            One visit.
          </Heading>
        </div>
        {steps.map((step, i) => (
          <div key={step.title} className="flex flex-col gap-3">
            <span className="display text-[56px] text-lime" aria-hidden="true">
              {i + 1}
            </span>
            <h3 className="m-0 text-[19px] font-semibold">{step.title}</h3>
            <p className="m-0 leading-relaxed text-muted">{step.body}</p>
            {step.note && (
              <p className="m-0 rounded-xl border border-line bg-surface px-3.5 py-3 text-[13px] leading-relaxed text-muted">
                {step.note}
              </p>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}

function Visit({ gym }: { gym: PublicGym }) {
  const directions = gym.address
    ? `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${gym.name}, ${gym.address}`)}`
    : null;
  return (
    <footer id="visit" className="scroll-mt-4 border-t border-line bg-[#11130d]">
      <div className="mx-auto flex max-w-[1320px] flex-col gap-14 px-8 pt-20 pb-10 max-sm:px-4">
        <div className="flex flex-wrap items-start justify-between gap-12">
          <div className="flex flex-[1_1_420px] flex-col gap-7">
            <Eyebrow className="text-lime">Book a visit</Eyebrow>
            <Heading size="section" className="text-[clamp(44px,7vw,104px)] text-lime">
              See you
              <br />
              on the floor.
            </Heading>
            <dl className="m-0 grid max-w-[480px] grid-cols-[90px_minmax(0,1fr)] gap-x-4 gap-y-3 text-[15px]">
              {gym.address && (
                <>
                  <dt className="text-muted">Address</dt>
                  <dd className="m-0">{gym.address}</dd>
                </>
              )}
              {gym.phone && (
                <>
                  <dt className="text-muted">Phone</dt>
                  <dd className="m-0 font-mono select-all">{gym.phone}</dd>
                </>
              )}
              {gym.opening_hours.length > 0 && (
                <>
                  <dt className="text-muted">Hours</dt>
                  <dd className="m-0 flex flex-col gap-1">
                    {gym.opening_hours.map((line) => (
                      <span key={line}>{line}</span>
                    ))}
                  </dd>
                </>
              )}
            </dl>
            <div className="flex flex-wrap gap-3">
              {gym.phone && (
                <a href={`tel:${gym.phone}`} className={buttonClasses("ghost")}>
                  Call {gym.name.split(" ")[0]}
                </a>
              )}
              {directions && (
                <a
                  href={directions}
                  target="_blank"
                  rel="noreferrer"
                  className={buttonClasses("ghost")}
                >
                  Get directions
                </a>
              )}
            </div>
          </div>
          <VisitForm
            slug={gym.slug}
            gymName={gym.name}
            address={gym.address}
            directions={directions}
            days={gym.visit_days}
          />
        </div>
        <div className="flex flex-wrap justify-between gap-4 border-t border-line pt-6 text-[13px] text-faint">
          <span>© {gym.name}</span>
          <Suspense fallback={footerLink("/enter", "", false)}>
            <AreaLink slug={gym.slug} render={footerLink} />
          </Suspense>
        </div>
      </div>
    </footer>
  );
}
