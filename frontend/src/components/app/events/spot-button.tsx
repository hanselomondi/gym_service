"use client";

import { type FormEvent, useEffect, useRef, useState, useTransition } from "react";

import { checkEventPayment, joinEvent, leaveEvent } from "@/app/g/[slug]/event-actions";
import { Button, ButtonLink } from "@/components/ui/button";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { TextField } from "@/components/ui/field";
import { describedBy, Field, FormDialog } from "@/components/ui/form-dialog";
import { ProblemNotice } from "@/components/ui/problem-notice";
import type { Event as GymEvent } from "@/lib/api";
import { priceLabel, spotAction } from "@/lib/events";
import { localPhone, PROMPT_POLL_MS, PROMPT_WAIT_MS } from "@/lib/payments";
import type { Problem } from "@/lib/problem";

type SpotEvent = Pick<
  GymEvent,
  | "id"
  | "title"
  | "state"
  | "price_kes"
  | "spots_left"
  | "registration_open"
  | "my_registration"
  | "can_join"
>;

/**
 * A member's spot at an event. Free: "I'm going". Paid: "Pay KES 1,500", which sends an
 * M-Pesa prompt and waits for the phone. Once going: "You're going ✓ · tap to cancel",
 * which asks first (and says a paid fee isn't refunded).
 */
export function SpotButton({
  slug,
  event: initial,
  defaultPhone = "",
}: {
  slug: string;
  event: SpotEvent;
  defaultPhone?: string;
}) {
  const confirm = useConfirm();
  const [event, setEvent] = useState(initial);
  const [shown, setShown] = useState(initial);
  if (initial !== shown) {
    // The page refreshed with newer data from the server.
    setShown(initial);
    setEvent(initial);
  }
  const [problem, setProblem] = useState<Problem | null>(null);
  const [paying, setPaying] = useState(false);
  const [phone, setPhone] = useState("");
  const [phoneError, setPhoneError] = useState<string>();
  const [slow, setSlow] = useState(false);
  const [pending, start] = useTransition();
  const action = spotAction(event);
  const price = priceLabel(event.price_kes);
  const paid = event.my_registration?.payment?.state === "paid";

  // While the prompt is on their phone, keep asking M-Pesa how it went.
  const busy = useRef(false);
  const waitingSince = useRef(0);
  useEffect(() => {
    if (action !== "waiting") return;
    waitingSince.current = Date.now();
    const timer = setInterval(async () => {
      if (busy.current) return;
      busy.current = true;
      try {
        const result = await checkEventPayment(slug, event.id);
        if (result.ok) setEvent(result.data);
        if (Date.now() - waitingSince.current > PROMPT_WAIT_MS) setSlow(true);
      } finally {
        busy.current = false;
      }
    }, PROMPT_POLL_MS);
    return () => clearInterval(timer);
  }, [action, slug, event.id]);

  function apply(result: Awaited<ReturnType<typeof joinEvent>>) {
    if (result.ok) setEvent(result.data);
    else setProblem(result.problem);
    return result.ok;
  }

  function join() {
    setProblem(null);
    start(async () => {
      apply(await joinEvent(slug, event.id));
    });
  }

  async function pay(e: FormEvent) {
    e.preventDefault();
    if (!phone.trim()) {
      setPhoneError("Enter the M-Pesa phone number to prompt.");
      return;
    }
    const ok = await confirm({
      title: `Send a ${price} M-Pesa request?`,
      body: `${phone.trim()} gets an M-Pesa prompt. Enter your PIN to pay for your spot at ${event.title}.`,
      confirmLabel: "Send request",
    });
    if (!ok) return;
    setProblem(null);
    start(async () => {
      const result = await joinEvent(slug, event.id, phone.trim());
      if (!result.ok) {
        const field = result.problem.errors?.phone_number?.[0];
        if (field) setPhoneError(field);
        else setProblem(result.problem);
        return;
      }
      setEvent(result.data);
      setPaying(false);
    });
  }

  async function leave() {
    const ok = await confirm({
      title: `Give up your spot at ${event.title}?`,
      body: paid
        ? `Your ${price} isn't refunded. Someone else can take the spot.`
        : "Someone else can take it. You can register again while there's room.",
      confirmLabel: "Give up my spot",
      danger: true,
    });
    if (!ok) return;
    setProblem(null);
    start(async () => {
      apply(await leaveEvent(slug, event.id));
    });
  }

  let control: React.ReactNode;
  switch (action) {
    case "join":
      control = (
        <Button disabled={pending} onClick={join} className="self-start">
          I&apos;m going
        </Button>
      );
      break;
    case "pay":
      control = (
        <FormDialog
          open={paying}
          onOpenChange={(next) => {
            setPaying(next);
            if (next) {
              setPhone(localPhone(defaultPhone));
              setPhoneError(undefined);
              setProblem(null);
            }
          }}
          trigger={<Button className="self-start">Pay {price}</Button>}
          title={`A spot at ${event.title}`}
          description={`${price}, paid with M-Pesa. The spot is held for you while the prompt is on your phone.`}
          submitLabel="Continue"
          pendingLabel="Sending…"
          pending={pending}
          onSubmit={pay}
        >
          <Field id={`spot-phone-${event.id}`} error={phoneError}>
            <TextField
              id={`spot-phone-${event.id}`}
              label="M-Pesa phone number"
              type="tel"
              inputMode="tel"
              autoComplete="tel"
              placeholder="0712 345 678"
              value={phone}
              onChange={(e) => {
                setPhone(e.target.value);
                setPhoneError(undefined);
              }}
              {...describedBy(`spot-phone-${event.id}`, phoneError)}
            />
          </Field>
          {problem && <ProblemNotice problem={problem} />}
        </FormDialog>
      );
      break;
    case "waiting":
      control = (
        <p
          role="status"
          className="m-0 rounded-xl border border-blue-edge bg-blue-deep px-4 py-3 text-sm text-blue"
        >
          {slow && action === "waiting"
            ? "M-Pesa hasn't answered yet. Your spot shows here as soon as it does."
            : `Check your phone: enter your M-Pesa PIN to pay ${price}. Your spot is held meanwhile.`}
        </p>
      );
      break;
    case "going":
      control = (
        <Button
          variant="ghost"
          aria-pressed="true"
          disabled={pending}
          onClick={leave}
          className="self-start"
        >
          You&apos;re going ✓ · tap to cancel
        </Button>
      );
      break;
    case "renew":
      control = (
        <p className="m-0 text-sm text-ink-soft">
          Events are for members with an active plan.{" "}
          <ButtonLink href="/me" variant="quiet" className="inline-flex">
            Renew to join
          </ButtonLink>
        </p>
      );
      break;
    default:
      control = (
        <Button disabled variant="quiet" className="self-start">
          {action === "full"
            ? "Full"
            : action === "cancelled"
              ? "Cancelled"
              : "Registration closed"}
        </Button>
      );
  }

  const lapsed = event.my_registration?.state === "lapsed" && action === "pay";
  return (
    <div className="flex flex-col gap-3">
      {lapsed && (
        <p className="m-0 text-sm text-amber-soft">
          Your last payment didn&apos;t go through
          {event.my_registration?.payment?.failure_reason
            ? `: ${event.my_registration.payment.failure_reason}`
            : "."}{" "}
          Try again while there&apos;s room.
        </p>
      )}
      {control}
      {problem && !paying && <ProblemNotice problem={problem} />}
    </div>
  );
}
