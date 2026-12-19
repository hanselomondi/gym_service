"use client";

import { type FormEvent, useState, useTransition } from "react";

import { voidPayment } from "@/app/g/[slug]/payment-actions";
import { Button } from "@/components/ui/button";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { TextField } from "@/components/ui/field";
import { describedBy, Field, FormDialog } from "@/components/ui/form-dialog";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { StatusPill } from "@/components/ui/status-pill";
import type { MyPayment, Payment } from "@/lib/api";
import { METHOD_LABEL, PAYMENT_STATE_LABEL } from "@/lib/payments";
import type { Problem } from "@/lib/problem";
import { formatDay, formatKes, formatLongDay } from "@/lib/subscriptions";

type AnyPayment = Payment | MyPayment;

function when(p: AnyPayment): string {
  return formatDay((p.paid_at ?? p.created_at).slice(0, 10));
}

/** Payments, newest first: amount, how, what it covered, and its state. */
export function PaymentList({
  slug,
  payments,
  personName,
  empty = "No payments yet.",
}: {
  slug?: string;
  payments: AnyPayment[];
  /** For the void copy; only admins see voiding. */
  personName?: string;
  empty?: string;
}) {
  if (!payments.length) return <p className="m-0 text-sm text-muted">{empty}</p>;
  return (
    <ul className="m-0 flex list-none flex-col divide-y divide-line p-0">
      {payments.map((p) => {
        const canVoid =
          slug && "available_transitions" in p && p.available_transitions.includes("void");
        return (
          <li key={p.id} className="flex flex-wrap items-center gap-x-4 gap-y-1.5 py-3">
            <div className="flex min-w-0 flex-1 flex-col gap-0.5">
              <span className="text-[15px] font-semibold">
                KES {formatKes(p.amount_kes)}{" "}
                <span className="font-normal text-muted">
                  · {METHOD_LABEL[p.method] ?? p.method}
                  {p.mpesa_receipt ? ` ${p.mpesa_receipt}` : ""}
                </span>
              </span>
              <span className="text-[13px] text-muted">
                {when(p)} · {p.plan.name}
                {p.period_count > 1 ? ` × ${p.period_count}` : ""}
                {p.covers_from && p.covers_to
                  ? ` · ${formatDay(p.covers_from)} – ${formatLongDay(p.covers_to)}`
                  : ""}
                {" · "}
                <span className="font-mono">{p.reference}</span>
              </span>
              {p.state === "failed" && p.failure_reason && (
                <span className="text-[13px] text-red-soft">{p.failure_reason}</span>
              )}
            </div>
            <StatusPill state={p.state} label={PAYMENT_STATE_LABEL[p.state] ?? p.state} />
            {canVoid && (
              <VoidDialog slug={slug} payment={p as Payment} personName={personName ?? ""} />
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** Admins only, on the latest payment: say why, then confirm. */
function VoidDialog({
  slug,
  payment,
  personName,
}: {
  slug: string;
  payment: Payment;
  personName: string;
}) {
  const confirm = useConfirm();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | undefined>();
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();
  const mpesa = payment.method !== "cash";

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!reason.trim()) {
      setError("Say why; it's kept in the log.");
      return;
    }
    setError(undefined);
    const ok = await confirm({
      title: `Void payment ${payment.reference}?`,
      body: `The ${payment.period_count > 1 ? `${payment.period_count} periods` : "period"} it paid for ${
        personName ? `are removed from ${personName}'s membership` : "are removed"
      } and the paid-until date moves back. This can't be undone.${
        mpesa ? " The M-Pesa money isn't sent back by this; refund it in M-Pesa." : ""
      }`,
      confirmLabel: "Void payment",
      danger: true,
    });
    if (!ok) return;
    startTransition(async () => {
      const result = await voidPayment(slug, payment.id, reason.trim());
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
          setReason("");
          setError(undefined);
          setProblem(null);
        }
      }}
      trigger={<Button variant="quiet">Void</Button>}
      title={`Void ${payment.reference}`}
      description={`KES ${formatKes(payment.amount_kes)} · ${METHOD_LABEL[payment.method] ?? payment.method}. Only for a payment recorded by mistake.`}
      submitLabel="Continue"
      pending={pending}
      onSubmit={submit}
    >
      <Field id="void-reason" error={error}>
        <TextField
          id="void-reason"
          label="Why (kept in the log)"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          placeholder="Recorded for the wrong person"
          {...describedBy("void-reason", error)}
        />
      </Field>
      {problem && <ProblemNotice problem={problem} />}
    </FormDialog>
  );
}
