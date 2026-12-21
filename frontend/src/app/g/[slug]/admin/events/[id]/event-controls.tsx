"use client";

import { type FormEvent, useState, useTransition } from "react";

import {
  cancelSpot,
  giveSpot,
  markRefunded,
  runEventTransition,
} from "@/app/g/[slug]/event-actions";
import { ShareToWhatsApp } from "@/components/app/events/share-button";
import { Button } from "@/components/ui/button";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { SelectField, TextField } from "@/components/ui/field";
import { describedBy, Field, FormDialog } from "@/components/ui/form-dialog";
import { ProblemNotice } from "@/components/ui/problem-notice";
import type { Event as GymEvent, EventRegistration } from "@/lib/api";
import { cleanMpesaCode } from "@/lib/payments";
import type { Problem } from "@/lib/problem";
import { formatKes } from "@/lib/subscriptions";

import { EventDialog } from "../event-dialog";

/**
 * Edit, plus the state changes the API offers (`available_transitions`): Publish, and Cancel,
 * which asks for a reason, says how many refunds it creates, and is irreversible.
 * After either, offers to share the news on WhatsApp.
 */
export function EventControls({
  slug,
  event,
  ended,
}: {
  slug: string;
  event: GymEvent;
  ended: boolean;
}) {
  const confirm = useConfirm();
  const [pending, start] = useTransition();
  const [problem, setProblem] = useState<Problem | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [reason, setReason] = useState("");
  const [reasonError, setReasonError] = useState<string>();
  const [shareText, setShareText] = useState<string | null>(null);
  const can = (name: string) => event.available_transitions.includes(name);
  const paidSpots = event.price_kes > 0 ? event.going_count : 0;

  async function publish() {
    const ok = await confirm({
      title: `Publish ${event.title}?`,
      body: "Members see it in the app and on the gym's site, and can register straight away.",
      confirmLabel: "Publish",
    });
    if (!ok) return;
    setProblem(null);
    start(async () => {
      const result = await runEventTransition(slug, event.id, "publish");
      if (result.ok) setShareText(result.data.share_text);
      else setProblem(result.problem);
    });
  }

  async function cancel(e: FormEvent) {
    e.preventDefault();
    if (!reason.trim()) {
      setReasonError("Say why; everyone with a spot gets this in their SMS.");
      return;
    }
    const ok = await confirm({
      title: `Cancel ${event.title}?`,
      body:
        event.going_count === 0
          ? "Nobody has registered yet. This can't be undone."
          : `${event.going_count} ${event.going_count === 1 ? "person gets" : "people get"} an SMS.${
              paidSpots > 0
                ? ` Up to ${paidSpots} paid ${paidSpots === 1 ? "spot becomes a refund" : "spots become refunds"} for you to send back.`
                : ""
            } This can't be undone.`,
      confirmLabel: "Cancel the event",
      cancelLabel: "Keep it",
      danger: true,
    });
    if (!ok) return;
    start(async () => {
      const result = await runEventTransition(slug, event.id, "cancel", reason.trim());
      if (!result.ok) {
        setProblem(result.problem);
        return;
      }
      setCancelling(false);
      setShareText(result.data.share_text);
    });
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2.5">
        {!ended && event.state !== "cancelled" && (
          <EventDialog slug={slug} event={event} trigger={<Button variant="ghost">Edit</Button>} />
        )}
        {can("publish") && (
          <Button disabled={pending} onClick={publish}>
            Publish
          </Button>
        )}
        {can("cancel") && (
          <FormDialog
            open={cancelling}
            onOpenChange={(next) => {
              setCancelling(next);
              if (next) {
                setReason("");
                setReasonError(undefined);
                setProblem(null);
              }
            }}
            trigger={<Button variant="danger">Cancel event</Button>}
            title={`Cancel ${event.title}`}
            description="Everyone with a spot gets an SMS with your reason. Anyone who paid is owed a refund, listed under Refunds to send."
            submitLabel="Continue"
            pending={pending}
            onSubmit={cancel}
          >
            <Field id="cancel-reason" error={reasonError}>
              <TextField
                id="cancel-reason"
                label="Reason"
                placeholder="e.g. Heavy rain is forecast"
                value={reason}
                onChange={(e) => {
                  setReason(e.target.value);
                  setReasonError(undefined);
                }}
                {...describedBy("cancel-reason", reasonError)}
              />
            </Field>
            {problem && <ProblemNotice problem={problem} />}
          </FormDialog>
        )}
      </div>
      {problem && !cancelling && <ProblemNotice problem={problem} />}
      {shareText && (
        <div
          role="status"
          className="flex flex-col gap-2 rounded-xl border border-lime/40 bg-surface px-4 py-3"
        >
          <p className="m-0 text-sm">Done. Tell the gym&apos;s WhatsApp group?</p>
          <ShareToWhatsApp text={shareText} />
        </div>
      )}
    </div>
  );
}

/**
 * One person's spot: Cancel spot (the gym's doing, so a paid spot is owed back), and
 * Mark refunded once the money has been sent back.
 */
export function SpotControls({
  slug,
  registration,
  eventTitle,
}: {
  slug: string;
  registration: EventRegistration;
  eventTitle: string;
}) {
  const confirm = useConfirm();
  const [pending, start] = useTransition();
  const [problem, setProblem] = useState<Problem | null>(null);
  const [refunding, setRefunding] = useState(false);
  const [note, setNote] = useState("");
  const [noteError, setNoteError] = useState<string>();
  const name = `${registration.member.first_name} ${registration.member.last_name}`.trim();
  const paid = registration.payments.some((p) => p.state === "paid");
  const canCancel = registration.available_transitions.includes("cancel");
  const owed = registration.refund_due_kes;

  async function cancel() {
    const ok = await confirm({
      title: `Cancel ${name}'s spot?`,
      body: `They get an SMS saying their spot at ${eventTitle} was cancelled.${
        paid ? ` Their KES ${formatKes(registration.price_kes)} is owed back to them.` : ""
      } This can't be undone.`,
      confirmLabel: "Cancel spot",
      cancelLabel: "Keep it",
      danger: true,
    });
    if (!ok) return;
    setProblem(null);
    start(async () => {
      const result = await cancelSpot(slug, registration.id);
      if (!result.ok) setProblem(result.problem);
    });
  }

  async function refunded(e: FormEvent) {
    e.preventDefault();
    if (!note.trim()) {
      setNoteError("Say how you sent it back, e.g. the M-Pesa code.");
      return;
    }
    start(async () => {
      const result = await markRefunded(slug, registration.id, note.trim());
      if (!result.ok) {
        setProblem(result.problem);
        return;
      }
      setRefunding(false);
    });
  }

  if (!canCancel && owed === 0) return null;
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-2">
        {canCancel && (
          <Button variant="quiet" disabled={pending} onClick={cancel}>
            Cancel spot
          </Button>
        )}
        {owed > 0 && (
          <FormDialog
            open={refunding}
            onOpenChange={(next) => {
              setRefunding(next);
              if (next) {
                setNote("");
                setNoteError(undefined);
                setProblem(null);
              }
            }}
            trigger={<Button variant="quiet">Mark refunded</Button>}
            title={`Refund ${name}`}
            description={`Send KES ${formatKes(owed)} back to ${registration.member.phone_number} yourself first, then note how.`}
            submitLabel="Mark refunded"
            pending={pending}
            onSubmit={refunded}
          >
            <Field id={`refund-note-${registration.id}`} error={noteError}>
              <TextField
                id={`refund-note-${registration.id}`}
                label="How it was sent"
                placeholder="e.g. M-Pesa SLK4H7XY99, or cash at the desk"
                value={note}
                onChange={(e) => {
                  setNote(e.target.value);
                  setNoteError(undefined);
                }}
                {...describedBy(`refund-note-${registration.id}`, noteError)}
              />
            </Field>
            {problem && <ProblemNotice problem={problem} />}
          </FormDialog>
        )}
      </div>
      {problem && !refunding && <ProblemNotice problem={problem} />}
    </div>
  );
}

type Method = "cash" | "mpesa_code";

/**
 * Give a member a spot from the desk. For a paid event, record the money received: cash, or
 * the code from an M-Pesa message.
 */
export function GiveSpotButton({
  slug,
  event,
  members,
}: {
  slug: string;
  event: GymEvent;
  members: Array<{ id: string; name: string }>;
}) {
  const confirm = useConfirm();
  const [open, setOpen] = useState(false);
  const [member, setMember] = useState("");
  const [method, setMethod] = useState<Method>("cash");
  const [code, setCode] = useState("");
  const [errors, setErrors] = useState<{ member?: string; code?: string }>({});
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, start] = useTransition();
  const paid = event.price_kes > 0;
  const price = `KES ${formatKes(event.price_kes)}`;

  async function submit(e: FormEvent) {
    e.preventDefault();
    const found: typeof errors = {};
    if (!member) found.member = "Choose who.";
    const cleaned = cleanMpesaCode(code);
    if (paid && method === "mpesa_code" && !cleaned)
      found.code = "10 letters and digits, e.g. SLK4H7XY2Q.";
    setErrors(found);
    setProblem(null);
    if (Object.keys(found).length) return;

    const who = members.find((m) => m.id === member)?.name ?? "";
    if (paid) {
      const ok = await confirm({
        title: method === "cash" ? `Received ${price} in cash?` : `Received ${price} by M-Pesa?`,
        body: `${who} gets a spot at ${event.title} and an SMS receipt.`,
        confirmLabel: `Yes, received ${price}`,
      });
      if (!ok) return;
    }
    start(async () => {
      const result = await giveSpot(
        slug,
        event.id,
        paid
          ? {
              member,
              method,
              amount_kes: event.price_kes,
              ...(method === "mpesa_code" ? { mpesa_receipt: cleaned ?? "" } : {}),
            }
          : { member },
      );
      if (!result.ok) {
        setProblem(result.problem);
        return;
      }
      setOpen(false);
    });
  }

  return (
    <FormDialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) {
          setMember("");
          setMethod("cash");
          setCode("");
          setErrors({});
          setProblem(null);
        }
      }}
      trigger={<Button variant="ghost">Give someone a spot</Button>}
      title={`A spot at ${event.title}`}
      description={
        paid
          ? `${price}, paid at the desk. Members can also pay with M-Pesa in the app.`
          : "Free. They get an SMS confirming their spot."
      }
      submitLabel="Give the spot"
      pending={pending}
      onSubmit={submit}
    >
      <Field id="spot-member" error={errors.member}>
        <SelectField
          id="spot-member"
          label="Member"
          value={member}
          onChange={(e) => {
            setMember(e.target.value);
            setErrors((x) => ({ ...x, member: undefined }));
          }}
          {...describedBy("spot-member", errors.member)}
        >
          <option value="">Choose a member…</option>
          {members.map((m) => (
            <option key={m.id} value={m.id}>
              {m.name}
            </option>
          ))}
        </SelectField>
      </Field>
      {paid && (
        <SelectField
          id="spot-method"
          label="Paid with"
          value={method}
          onChange={(e) => setMethod(e.target.value as Method)}
        >
          <option value="cash">Cash</option>
          <option value="mpesa_code">M-Pesa (enter the code)</option>
        </SelectField>
      )}
      {paid && method === "mpesa_code" && (
        <Field id="spot-code" error={errors.code}>
          <TextField
            id="spot-code"
            label="M-Pesa code"
            placeholder="SLK4H7XY2Q"
            autoCapitalize="characters"
            value={code}
            onChange={(e) => {
              setCode(e.target.value);
              setErrors((x) => ({ ...x, code: undefined }));
            }}
            {...describedBy("spot-code", errors.code)}
          />
        </Field>
      )}
      {problem && <ProblemNotice problem={problem} />}
    </FormDialog>
  );
}
