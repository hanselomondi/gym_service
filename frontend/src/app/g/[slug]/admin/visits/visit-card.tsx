"use client";

import Link from "next/link";
import { type FormEvent, useState, useTransition } from "react";

import { Button } from "@/components/ui/button";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { TextField } from "@/components/ui/field";
import { Initials } from "@/components/ui/primitives";
import { StatusPill } from "@/components/ui/status-pill";
import type { VisitRequest } from "@/lib/api";
import { localPhone } from "@/lib/payments";
import { problemMessage } from "@/lib/problem";
import { gymToday } from "@/lib/subscriptions";
import {
  askedFor,
  DEFAULT_TIME,
  formatWhen,
  gymDateTime,
  type PartOfDay,
  VISIT_STATE_LABEL,
  visitStatusLine,
} from "@/lib/visits";

import { answerVisit } from "./actions";

/** Where "Onboard as member" shows: they came, or might still join without a visit. */
const JOINABLE_AFTER = new Set(["visited", "no_show", "expired"]);

/**
 * One request: who, what they asked for, where it stands, and the answers its state allows
 * (from `available_transitions`). Every answer asks first; the ones that text the visitor
 * say exactly what the SMS will say.
 */
export function VisitCard({
  slug,
  gymName,
  visit,
}: {
  slug: string;
  gymName: string;
  visit: VisitRequest;
}) {
  const confirm = useConfirm();
  const [pending, startTransition] = useTransition();
  const [failure, setFailure] = useState<{ title: string; detail?: string } | null>(null);
  const [choosingTime, setChoosingTime] = useState(visit.state === "new");
  const [day, setDay] = useState(
    visit.visit_at ? gymToday(new Date(visit.visit_at)) : visit.preferred_day,
  );
  const [time, setTime] = useState(
    visit.visit_at
      ? formatWhen(visit.visit_at).split(", ")[1]
      : DEFAULT_TIME[visit.part_of_day as PartOfDay],
  );

  const first = visit.name.split(" ")[0];
  const phone = localPhone(visit.phone_number);
  const can = new Set(visit.available_transitions);
  const booked = visit.state === "confirmed";

  function run(transition: string, body: { visit_at?: string } = {}) {
    setFailure(null);
    startTransition(async () => {
      const result = await answerVisit(slug, visit.id, transition, body);
      if (!result.ok) setFailure(problemMessage(result.problem));
    });
  }

  async function book(event: FormEvent) {
    event.preventDefault();
    const at = gymDateTime(day, time);
    if (new Date(at) <= new Date()) {
      setFailure({ title: "That time has passed", detail: "Choose a time later than now." });
      return;
    }
    const when = formatWhen(at);
    const ok = await confirm({
      title: booked ? "Move this visit?" : "Confirm this visit?",
      body: (
        <>
          We will text {visit.name} on {phone}: &ldquo;Your visit to {gymName}{" "}
          {booked ? "has moved to" : "is booked for"} {when}.&rdquo; The SMS cannot be unsent.
        </>
      ),
      confirmLabel: "Confirm and send SMS",
    });
    if (ok) run("confirm", { visit_at: at });
  }

  async function decline() {
    const ok = await confirm(
      booked && visit.visit_at
        ? {
            title: "Cancel this visit?",
            body: `${first} will get an SMS saying the visit on ${formatWhen(visit.visit_at)} is cancelled. The request moves to Closed.`,
            confirmLabel: "Cancel visit and send SMS",
            cancelLabel: "Keep the visit",
            danger: true,
          }
        : {
            title: "Decline this request?",
            body: `${first} will get an SMS saying we could not book this visit. The request moves to Closed.`,
            confirmLabel: "Decline and send SMS",
            danger: true,
          },
    );
    if (ok) run("decline");
  }

  async function visited() {
    const ok = await confirm({
      title: "Mark as visited?",
      body: `Record that ${first} came in. You can then onboard them as a member.`,
      confirmLabel: "Mark as visited",
    });
    if (ok) run("visited");
  }

  async function noShow() {
    const ok = await confirm({
      title: "Mark as no-show?",
      body: `Record that ${first} did not come. The request moves to Closed.`,
      confirmLabel: "Mark as no-show",
      danger: true,
    });
    if (ok) run("no_show");
  }

  return (
    <article
      aria-label={visit.name}
      className="flex flex-col gap-4 rounded-2xl border border-line bg-surface px-5 py-4.5"
    >
      <div className="flex flex-wrap items-start gap-3.5">
        <Initials name={visit.name} />
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h3 className="m-0 text-base font-semibold">{visit.name}</h3>
            <StatusPill state={visit.state} label={VISIT_STATE_LABEL[visit.state]} />
          </div>
          <span className="font-mono text-[13px] text-ink-soft">
            {phone} · asked for {askedFor(visit.preferred_day, visit.part_of_day)}
          </span>
          <span className="text-[13px] text-muted">{visitStatusLine(visit)}</span>
        </div>
      </div>

      {can.has("confirm") && choosingTime && (
        <form onSubmit={book} className="flex flex-wrap items-end gap-3">
          <TextField
            id={`visit-${visit.id}-day`}
            label="Day"
            type="date"
            min={gymToday()}
            value={day}
            onChange={(e) => setDay(e.target.value)}
            required
          />
          <TextField
            id={`visit-${visit.id}-time`}
            label="Time"
            type="time"
            step={300}
            value={time}
            onChange={(e) => setTime(e.target.value)}
            required
          />
          <Button type="submit" disabled={pending}>
            Confirm and send SMS
          </Button>
          {!booked && can.has("decline") && (
            <Button type="button" variant="ghost" onClick={decline} disabled={pending}>
              Decline
            </Button>
          )}
          {booked && (
            <Button type="button" variant="quiet" onClick={() => setChoosingTime(false)}>
              Keep the time
            </Button>
          )}
        </form>
      )}

      <div className="flex flex-wrap gap-2.5 empty:hidden">
        {booked && can.has("visited") && (
          <Button onClick={visited} disabled={pending}>
            They visited
          </Button>
        )}
        {can.has("no_show") && (
          <Button variant="ghost" onClick={noShow} disabled={pending}>
            No-show
          </Button>
        )}
        {booked && can.has("confirm") && !choosingTime && (
          <Button variant="ghost" onClick={() => setChoosingTime(true)} disabled={pending}>
            Change time
          </Button>
        )}
        {booked && can.has("decline") && (
          <Button variant="ghost" onClick={decline} disabled={pending}>
            Cancel visit
          </Button>
        )}
        {JOINABLE_AFTER.has(visit.state) && (
          <Link
            href={`/admin/people?from_visit=${visit.id}`}
            className="text-sm font-semibold text-lime hover:text-lime-hover"
          >
            Onboard as member
          </Link>
        )}
      </div>

      {failure && (
        <div
          role="alert"
          className="rounded-xl border border-red-edge bg-red-deep px-4 py-3 text-sm"
        >
          <p className="m-0 font-semibold">{failure.title}</p>
          {failure.detail && <p className="m-0 mt-1 text-ink-soft">{failure.detail}</p>}
        </div>
      )}
    </article>
  );
}
