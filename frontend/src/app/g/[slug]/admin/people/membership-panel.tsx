"use client";

import Link from "next/link";
import { type FormEvent, type ReactNode, useState, useTransition } from "react";

import { PayDialog } from "@/components/app/payments/pay-dialog";
import { PaymentList } from "@/components/app/payments/payment-list";
import { Button } from "@/components/ui/button";
import { useConfirm, type ConfirmOptions } from "@/components/ui/confirm-dialog";
import { SelectField, TextField } from "@/components/ui/field";
import { describedBy, Field, FormDialog } from "@/components/ui/form-dialog";
import { KeyValue } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { StatusPill } from "@/components/ui/status-pill";
import type { Eligibility, Payment, Plan, Subscription } from "@/lib/api";
import { fieldErrorsFrom } from "@/lib/onboarding";
import type { Problem } from "@/lib/problem";
import {
  type DurationUnit,
  formatKes,
  formatLongDay,
  perDuration,
  type RenewalReason,
  renewalNoticeForAdmin,
} from "@/lib/subscriptions";

import {
  addDependant,
  addEligibility,
  changeSubscriptionPlan,
  runTransition,
  subscribePerson,
} from "./actions";

type PlanOption = Pick<
  Plan,
  "id" | "name" | "price_kes" | "duration_count" | "duration_unit" | "max_seats" | "eligibility"
>;

function priceLine(plan: Pick<Plan, "price_kes" | "duration_count" | "duration_unit">) {
  return `KES ${formatKes(plan.price_kes)} ${perDuration(plan.duration_count, plan.duration_unit as DurationUnit)}`;
}

/** Runs a server action after a confirmation, and keeps its error to show. */
function useConfirmedAction() {
  const confirm = useConfirm();
  const [pending, startTransition] = useTransition();
  const [problem, setProblem] = useState<Problem | null>(null);
  async function run(
    options: ConfirmOptions,
    action: () => Promise<{ ok: true } | { ok: false; problem: Problem }>,
  ) {
    if (!(await confirm(options))) return;
    setProblem(null);
    startTransition(async () => {
      const result = await action();
      if (!result.ok) setProblem(result.problem);
    });
  }
  return { run, pending, problem };
}

/**
 * The "Membership" part of a person's detail panel: their plan, paid-until date, what the
 * next renewal will be, who else is covered, their payments and their student proof.
 * Every change asks first.
 */
export function MembershipPanel({
  slug,
  memberId,
  firstName,
  memberState,
  subscription,
  eligibilities,
  plans,
  payments,
}: {
  slug: string;
  memberId: string;
  firstName: string;
  memberState: string;
  subscription: Subscription | null;
  eligibilities: Eligibility[];
  plans: PlanOption[];
  payments: Payment[];
}) {
  const hasValidProof = eligibilities.some((e) => e.valid_today);
  return (
    <section className="flex flex-col gap-3 border-t border-line pt-4" aria-label="Membership">
      <span className="eyebrow">Membership</span>
      {subscription ? (
        <SubscriptionDetails
          slug={slug}
          firstName={firstName}
          subscription={subscription}
          plans={plans}
          hasValidProof={hasValidProof}
          payments={payments}
        />
      ) : memberState === "deactivated" ? (
        <p className="m-0 text-sm text-muted">Not on a plan. Reactivate them to put them on one.</p>
      ) : (
        <div className="flex flex-col gap-3">
          <p className="m-0 text-sm text-muted">Not on a plan yet.</p>
          <SubscribeDialog
            slug={slug}
            memberId={memberId}
            firstName={firstName}
            plans={plans}
            hasValidProof={hasValidProof}
          />
        </div>
      )}
      <ProofSection
        slug={slug}
        memberId={memberId}
        firstName={firstName}
        eligibilities={eligibilities}
      />
    </section>
  );
}

// --- Subscription ----------------------------------------------------------------------

const TRANSITION_COPY: Record<
  string,
  (name: string) => { label: string; title: string; body: string; danger?: boolean }
> = {
  suspend: (name) => ({
    label: "Suspend",
    title: `Suspend ${name}'s membership?`,
    body: `${name} can't use the door until you reinstate them. Their paid-until date doesn't move, so suspended days are not given back.`,
  }),
  reinstate: (name) => ({
    label: "Reinstate",
    title: `Reinstate ${name}'s membership?`,
    body: `${name} can use the door again until their paid-until date.`,
  }),
  cancel: (name) => ({
    label: "Cancel membership",
    title: `Cancel ${name}'s membership?`,
    body: `${name} and everyone on their plan lose door access straight away, and the subscription can't be reopened. To come back, they start a new one.`,
    danger: true,
  }),
};

function SubscriptionDetails({
  slug,
  firstName,
  subscription: sub,
  plans,
  hasValidProof,
  payments,
}: {
  slug: string;
  firstName: string;
  subscription: Subscription;
  plans: PlanOption[];
  hasValidProof: boolean;
  payments: Payment[];
}) {
  const { run, pending, problem } = useConfirmedAction();
  const period = sub.current_period;
  const renewalNote = renewalNoticeForAdmin(sub.renewal.reason as RenewalReason, sub.renewal.plan);
  const seats = sub.plan.max_seats ?? 1;
  const open = sub.state !== "cancelled";

  return (
    <div className="flex flex-col gap-3.5">
      <KeyValue
        items={[
          ["Plan", `${sub.plan.name} · ${priceLine(sub.plan)}`],
          ["Status", <StatusPill key="s" state={sub.state} />],
          [
            "Paid until",
            sub.ends_on ? (
              <span key="p">
                {formatLongDay(sub.ends_on)}
                {sub.days_left !== null && sub.days_left !== undefined && (
                  <span className="text-muted">
                    {" "}
                    · {sub.days_left === 0 ? "ended" : `${sub.days_left} days left`}
                  </span>
                )}
              </span>
            ) : (
              "Not paid yet"
            ),
          ],
          ...(period && period.price_kes !== sub.plan.price_kes
            ? ([["Paid", `KES ${formatKes(period.price_kes)} for this period`]] as Array<
                [string, ReactNode]
              >)
            : []),
          ...(seats > 1
            ? ([["People covered", `${sub.seats_used} of ${seats}`]] as Array<[string, ReactNode]>)
            : []),
        ]}
      />
      {renewalNote && (
        <p className="m-0 rounded-xl border border-amber-edge bg-amber-deep px-3.5 py-2.5 text-[13px] text-amber-soft">
          {renewalNote}
        </p>
      )}
      {sub.state === "pending_payment" && (
        <p className="m-0 text-[13px] text-muted">Starts when the first payment is recorded.</p>
      )}

      {seats > 1 && <Dependants slug={slug} subscription={sub} seats={seats} />}

      <section aria-label="Payments" className="flex flex-col gap-2.5">
        <span className="text-[13px] font-semibold text-ink-soft">Payments</span>
        {open && (
          <div className="flex flex-wrap gap-2.5">
            <PayDialog
              slug={slug}
              who={{ subscription: sub.id }}
              mode="cash"
              personName={firstName}
            />
            <PayDialog
              slug={slug}
              who={{ subscription: sub.id }}
              mode="code"
              personName={firstName}
              triggerVariant="ghost"
            />
            <PayDialog
              slug={slug}
              who={{ subscription: sub.id }}
              mode="prompt"
              personName={firstName}
              defaultPhone={sub.holder.phone_number}
              triggerVariant="ghost"
            />
          </div>
        )}
        <PaymentList slug={slug} payments={payments.slice(0, 5)} personName={firstName} />
        {payments.length > 5 && (
          <Link
            href={`/g/${slug}/admin/payments?member=${sub.member}`}
            className="text-sm text-lime hover:text-lime-hover"
          >
            All of {firstName}&apos;s payments
          </Link>
        )}
      </section>

      {open && (
        <div className="flex flex-wrap gap-2.5">
          <ChangePlanDialog
            slug={slug}
            firstName={firstName}
            subscription={sub}
            plans={plans}
            hasValidProof={hasValidProof}
          />
          {sub.available_transitions.map((name) => {
            const copy = TRANSITION_COPY[name]?.(firstName);
            if (!copy) return null;
            return (
              <Button
                key={name}
                variant={copy.danger ? "danger" : "ghost"}
                disabled={pending}
                onClick={() =>
                  run(
                    {
                      title: copy.title,
                      body: copy.body,
                      confirmLabel: copy.label,
                      danger: copy.danger,
                    },
                    () => runTransition(slug, "subscription", sub.id, name),
                  )
                }
              >
                {copy.label}
              </Button>
            );
          })}
        </div>
      )}
      {problem && <ProblemNotice problem={problem} />}
    </div>
  );
}

function PlanSelect({
  id,
  value,
  onChange,
  plans,
  hasValidProof,
  error,
  exclude,
}: {
  id: string;
  value: string;
  onChange: (value: string) => void;
  plans: PlanOption[];
  hasValidProof: boolean;
  error?: string;
  exclude?: string;
}) {
  return (
    <Field id={id} error={error}>
      <SelectField
        id={id}
        label="Plan"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        {...describedBy(id, error)}
      >
        <option value="">Choose a plan…</option>
        {plans
          .filter((p) => p.id !== exclude)
          .map((p) => {
            const needsProof = p.eligibility === "student" && !hasValidProof;
            return (
              <option key={p.id} value={p.id} disabled={needsProof}>
                {p.name} · {priceLine(p)}
                {needsProof ? " (needs student proof)" : ""}
              </option>
            );
          })}
      </SelectField>
    </Field>
  );
}

function SubscribeDialog({
  slug,
  memberId,
  firstName,
  plans,
  hasValidProof,
}: {
  slug: string;
  memberId: string;
  firstName: string;
  plans: PlanOption[];
  hasValidProof: boolean;
}) {
  const confirm = useConfirm();
  const [open, setOpen] = useState(false);
  const [planId, setPlanId] = useState("");
  const [holderUsesSeat, setHolderUsesSeat] = useState(true);
  const [error, setError] = useState<string | undefined>();
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();
  const plan = plans.find((p) => p.id === planId);
  const multiSeat = (plan?.max_seats ?? 1) > 1;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setProblem(null);
    if (!plan) {
      setError("Choose a plan.");
      return;
    }
    const ok = await confirm({
      title: `Put ${firstName} on ${plan.name}?`,
      body: `${priceLine(plan)}. The membership starts when the first payment is recorded, and the door opens for ${firstName} from then.`,
      confirmLabel: "Put on plan",
    });
    if (!ok) return;
    startTransition(async () => {
      const result = await subscribePerson(
        slug,
        memberId,
        plan.id,
        multiSeat ? holderUsesSeat : true,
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
          setPlanId("");
          setHolderUsesSeat(true);
          setError(undefined);
          setProblem(null);
        }
      }}
      trigger={<Button className="self-start">Put on a plan</Button>}
      title={`Put ${firstName} on a plan`}
      description="Student plans need a valid student proof first; add it under Student proof."
      submitLabel="Continue"
      pending={pending}
      onSubmit={submit}
    >
      <PlanSelect
        id="subscribe-plan"
        value={planId}
        onChange={(v) => {
          setPlanId(v);
          setError(undefined);
        }}
        plans={plans}
        hasValidProof={hasValidProof}
        error={error}
      />
      {multiSeat && (
        <label className="flex items-start gap-3 text-sm text-ink-soft">
          <input
            type="checkbox"
            checked={holderUsesSeat}
            onChange={(e) => setHolderUsesSeat(e.target.checked)}
            className="mt-0.5 size-4 accent-lime"
          />
          <span>
            {firstName} trains too (uses one of the {plan?.max_seats} places). Untick if {firstName}{" "}
            only pays for others.
          </span>
        </label>
      )}
      {problem && <ProblemNotice problem={problem} />}
    </FormDialog>
  );
}

function ChangePlanDialog({
  slug,
  firstName,
  subscription: sub,
  plans,
  hasValidProof,
}: {
  slug: string;
  firstName: string;
  subscription: Subscription;
  plans: PlanOption[];
  hasValidProof: boolean;
}) {
  const confirm = useConfirm();
  const [open, setOpen] = useState(false);
  const [planId, setPlanId] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | undefined>();
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();

  async function submit(event: FormEvent) {
    event.preventDefault();
    setProblem(null);
    const plan = plans.find((p) => p.id === planId);
    if (!plan) {
      setError("Choose a plan.");
      return;
    }
    const ok = await confirm({
      title: `Move ${firstName} to ${plan.name}?`,
      body: sub.ends_on
        ? `From their next renewal (after ${formatLongDay(sub.ends_on)}) they pay ${priceLine(plan)}. The period they've paid for doesn't change.`
        : `Their first payment will be ${priceLine(plan)}.`,
      confirmLabel: "Change plan",
    });
    if (!ok) return;
    startTransition(async () => {
      const result = await changeSubscriptionPlan(slug, sub.id, plan.id, reason.trim());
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
          setPlanId("");
          setReason("");
          setError(undefined);
          setProblem(null);
        }
      }}
      trigger={<Button variant="ghost">Change plan</Button>}
      title={`Change ${firstName}'s plan`}
      description="Takes effect at their next renewal; what they've already paid for stays as it is."
      submitLabel="Continue"
      pending={pending}
      onSubmit={submit}
    >
      <PlanSelect
        id="change-plan"
        value={planId}
        onChange={(v) => {
          setPlanId(v);
          setError(undefined);
        }}
        plans={plans}
        hasValidProof={hasValidProof}
        error={error}
        exclude={sub.plan.id}
      />
      <TextField
        id="change-plan-reason"
        label="Reason (optional, kept in the log)"
        value={reason}
        onChange={(e) => setReason(e.target.value)}
      />
      {problem && <ProblemNotice problem={problem} />}
    </FormDialog>
  );
}

// --- Dependants ----------------------------------------------------------------------------

function Dependants({
  slug,
  subscription: sub,
  seats,
}: {
  slug: string;
  subscription: Subscription;
  seats: number;
}) {
  const { run, pending, problem } = useConfirmedAction();
  const full = sub.seats_used >= seats;
  return (
    <div className="flex flex-col gap-2.5">
      <span className="text-[13px] font-semibold text-ink-soft">Also covered</span>
      {sub.dependants.length === 0 ? (
        <p className="m-0 text-sm text-muted">Nobody else yet.</p>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-2 p-0">
          {sub.dependants.map((d) => (
            <li key={d.id} className="flex items-center justify-between gap-3 text-sm">
              <span>
                {d.first_name} {d.last_name}
                {d.phone_number && (
                  <span className="font-mono text-xs text-faint"> {d.phone_number}</span>
                )}
              </span>
              {d.available_transitions.includes("remove") && sub.state !== "cancelled" && (
                <Button
                  variant="quiet"
                  className="min-h-9 px-3 text-xs"
                  disabled={pending}
                  onClick={() =>
                    run(
                      {
                        title: `Remove ${d.first_name} from this plan?`,
                        body: `${d.first_name} keeps door access until the current period ends, and isn't covered from the next renewal.`,
                        confirmLabel: "Remove",
                        danger: true,
                      },
                      () => runTransition(slug, "dependant", d.id, "remove"),
                    )
                  }
                >
                  Remove
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {sub.state !== "cancelled" &&
        (full ? (
          <p className="m-0 text-[13px] text-muted">Every place on this plan is taken.</p>
        ) : (
          <AddDependantDialog slug={slug} subscription={sub} />
        ))}
      {problem && <ProblemNotice problem={problem} />}
    </div>
  );
}

function AddDependantDialog({
  slug,
  subscription: sub,
}: {
  slug: string;
  subscription: Subscription;
}) {
  const confirm = useConfirm();
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState({ first_name: "", last_name: "", phone_number: "" });
  const [errors, setErrors] = useState<Record<string, string | undefined>>({});
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();

  async function submit(event: FormEvent) {
    event.preventDefault();
    setProblem(null);
    const found: Record<string, string> = {};
    if (!values.first_name.trim()) found.first_name = "Enter their first name.";
    if (!values.last_name.trim()) found.last_name = "Enter their last name.";
    setErrors(found);
    if (Object.keys(found).length) return;
    const name = values.first_name.trim();
    const ok = await confirm({
      title: `Add ${name} to ${sub.holder.first_name}'s plan?`,
      body: sub.ends_on
        ? `${name} is covered from the next renewal (after ${formatLongDay(sub.ends_on)}). The current period's places are fixed.`
        : `${name} is covered from the first payment.`,
      confirmLabel: "Add",
    });
    if (!ok) return;
    startTransition(async () => {
      const result = await addDependant(slug, {
        subscription: sub.id,
        first_name: values.first_name.trim(),
        last_name: values.last_name.trim(),
        phone_number: values.phone_number.trim(),
      });
      if (!result.ok) {
        const fields = fieldErrorsFrom(result.problem.errors) as Record<string, string>;
        setErrors(fields);
        if (!Object.keys(fields).length) setProblem(result.problem);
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
          setValues({ first_name: "", last_name: "", phone_number: "" });
          setErrors({});
          setProblem(null);
        }
      }}
      trigger={
        <Button variant="quiet" className="self-start">
          Add someone
        </Button>
      }
      title="Add someone to this plan"
      description="They only get door access: no login and no app."
      submitLabel="Continue"
      pending={pending}
      onSubmit={submit}
    >
      <div className="grid grid-cols-2 gap-4 max-sm:grid-cols-1">
        {(["first_name", "last_name"] as const).map((key) => (
          <Field key={key} id={`dependant-${key}`} error={errors[key]}>
            <TextField
              id={`dependant-${key}`}
              label={key === "first_name" ? "First name" : "Last name"}
              autoComplete="off"
              value={values[key]}
              onChange={(e) => setValues((v) => ({ ...v, [key]: e.target.value }))}
              {...describedBy(`dependant-${key}`, errors[key])}
            />
          </Field>
        ))}
      </div>
      <Field id="dependant-phone" error={errors.phone_number}>
        <TextField
          id="dependant-phone"
          label="Phone number (optional)"
          type="tel"
          inputMode="tel"
          autoComplete="off"
          value={values.phone_number}
          onChange={(e) => setValues((v) => ({ ...v, phone_number: e.target.value }))}
          {...describedBy("dependant-phone", errors.phone_number)}
        />
      </Field>
      {problem && <ProblemNotice problem={problem} />}
    </FormDialog>
  );
}

// --- Student proof -----------------------------------------------------------------------------

function ProofSection({
  slug,
  memberId,
  firstName,
  eligibilities,
}: {
  slug: string;
  memberId: string;
  firstName: string;
  eligibilities: Eligibility[];
}) {
  const { run, pending, problem } = useConfirmedAction();
  return (
    <div className="flex flex-col gap-2.5 pt-1">
      <span className="text-[13px] font-semibold text-ink-soft">Student proof</span>
      {eligibilities.length === 0 ? (
        <p className="m-0 text-sm text-muted">None recorded.</p>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-2 p-0">
          {eligibilities.map((e) => (
            <li key={e.id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
              <span>
                {e.id_type} <span className="font-mono text-faint">••{e.id_last4}</span>
                <span className="text-muted">
                  {" "}
                  · {e.valid_today ? "valid until" : "ended"} {formatLongDay(e.valid_until)}
                </span>
              </span>
              {e.state === "revoked" ? (
                <StatusPill state="revoked" />
              ) : (
                e.available_transitions.includes("revoke") && (
                  <Button
                    variant="quiet"
                    className="min-h-9 px-3 text-xs"
                    disabled={pending}
                    onClick={() =>
                      run(
                        {
                          title: `Revoke ${firstName}'s ${e.id_type}?`,
                          body: `It stops counting as student proof. If ${firstName} is on a student plan, they move to its regular plan at the next renewal unless other proof is valid.`,
                          confirmLabel: "Revoke",
                          danger: true,
                        },
                        () => runTransition(slug, "eligibility", e.id, "revoke"),
                      )
                    }
                  >
                    Revoke
                  </Button>
                )
              )}
            </li>
          ))}
        </ul>
      )}
      <AddProofDialog slug={slug} memberId={memberId} firstName={firstName} />
      {problem && <ProblemNotice problem={problem} />}
    </div>
  );
}

function AddProofDialog({
  slug,
  memberId,
  firstName,
}: {
  slug: string;
  memberId: string;
  firstName: string;
}) {
  const [open, setOpen] = useState(false);
  const empty = {
    rule: "student_id" as "student_id" | "age_under",
    id_type: "",
    id_last4: "",
    card_expiry: "",
    date_of_birth: "",
  };
  const [values, setValues] = useState(empty);
  const [errors, setErrors] = useState<Record<string, string | undefined>>({});
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();
  const set = (key: keyof typeof empty, value: string) => {
    setValues((v) => ({ ...v, [key]: value }));
    setErrors((e) => ({ ...e, [key]: undefined }));
  };

  function submit(event: FormEvent) {
    event.preventDefault();
    setProblem(null);
    const found: Record<string, string> = {};
    if (!values.id_type.trim()) found.id_type = "Say what the ID is.";
    if (!/^[A-Za-z0-9]{1,4}$/.test(values.id_last4))
      found.id_last4 = "The last 4 letters or digits.";
    if (values.rule === "age_under" && !values.date_of_birth)
      found.date_of_birth = "Needed to check the age.";
    setErrors(found);
    if (Object.keys(found).length) return;
    // Recording proof changes nothing on its own (no price, no plan), so it doesn't ask first.
    startTransition(async () => {
      const result = await addEligibility(slug, {
        member: memberId,
        rule: values.rule,
        id_type: values.id_type.trim(),
        id_last4: values.id_last4,
        card_expiry: values.rule === "student_id" && values.card_expiry ? values.card_expiry : null,
        date_of_birth: values.rule === "age_under" ? values.date_of_birth : null,
      });
      if (!result.ok) {
        const fields = fieldErrorsFrom(result.problem.errors) as Record<string, string>;
        setErrors(fields);
        if (!Object.keys(fields).length) setProblem(result.problem);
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
          setValues(empty);
          setErrors({});
          setProblem(null);
        }
      }}
      trigger={
        <Button variant="quiet" className="self-start">
          Add student proof
        </Button>
      }
      title={`Record ${firstName}'s ID`}
      description="Check the ID in person. Only its type and last 4 characters are kept, never the full number or a photo."
      submitLabel="Save proof"
      pending={pending}
      onSubmit={submit}
    >
      <SelectField
        id="proof-rule"
        label="Proof"
        value={values.rule}
        onChange={(e) => set("rule", e.target.value)}
      >
        <option value="student_id">Student ID</option>
        <option value="age_under">National ID or passport (under the age limit)</option>
      </SelectField>
      <div className="grid grid-cols-[1.6fr_1fr] gap-4 max-sm:grid-cols-1">
        <Field id="proof-type" error={errors.id_type}>
          <TextField
            id="proof-type"
            label="ID"
            placeholder={
              values.rule === "student_id" ? "e.g. University of Nairobi" : "e.g. National ID"
            }
            value={values.id_type}
            onChange={(e) => set("id_type", e.target.value)}
            {...describedBy("proof-type", errors.id_type)}
          />
        </Field>
        <Field id="proof-last4" error={errors.id_last4}>
          <TextField
            id="proof-last4"
            label="Last 4 characters"
            maxLength={4}
            autoComplete="off"
            className="font-mono"
            value={values.id_last4}
            onChange={(e) => set("id_last4", e.target.value.replace(/[^A-Za-z0-9]/g, ""))}
            {...describedBy("proof-last4", errors.id_last4)}
          />
        </Field>
      </div>
      {values.rule === "student_id" ? (
        <Field id="proof-expiry" error={errors.card_expiry}>
          <TextField
            id="proof-expiry"
            label="Card expiry (optional)"
            type="date"
            value={values.card_expiry}
            onChange={(e) => set("card_expiry", e.target.value)}
            hint="No expiry on the card? Leave it empty: it counts for 12 months."
            {...describedBy("proof-expiry", errors.card_expiry)}
          />
        </Field>
      ) : (
        <Field id="proof-dob" error={errors.date_of_birth}>
          <TextField
            id="proof-dob"
            label="Date of birth"
            type="date"
            value={values.date_of_birth}
            onChange={(e) => set("date_of_birth", e.target.value)}
            hint="It counts until the day before they reach the gym's age limit."
            {...describedBy("proof-dob", errors.date_of_birth)}
          />
        </Field>
      )}
      {problem && <ProblemNotice problem={problem} />}
    </FormDialog>
  );
}
