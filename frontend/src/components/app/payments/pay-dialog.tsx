"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { type FormEvent, type ReactNode, useEffect, useRef, useState, useTransition } from "react";

import {
  checkPayment,
  type Payer,
  quotePayment,
  recordPayment,
  sendPrompt,
} from "@/app/g/[slug]/payment-actions";
import { Button } from "@/components/ui/button";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { SelectField, TextField } from "@/components/ui/field";
import { describedBy, Field, FormDialog } from "@/components/ui/form-dialog";
import { ProblemNotice } from "@/components/ui/problem-notice";
import type { MyPayment, Payment, PaymentQuote } from "@/lib/api";
import {
  cleanMpesaCode,
  localPhone,
  periodsLabel,
  PROMPT_POLL_MS,
  PROMPT_WAIT_MS,
} from "@/lib/payments";
import type { Problem } from "@/lib/problem";
import { type DurationUnit, formatDay, formatKes, formatLongDay } from "@/lib/subscriptions";

export type PayMode = "cash" | "code" | "prompt";

type Stage =
  | { name: "form" }
  | { name: "waiting"; payment: Payment | MyPayment; since: number }
  | { name: "slow"; payment: Payment | MyPayment }
  | { name: "paid"; payment: Payment | MyPayment }
  | { name: "failed"; payment: Payment | MyPayment };

type Errors = {
  plan?: string;
  period_count?: string;
  phone_number?: string;
  mpesa_receipt?: string;
};

function titles(mode: PayMode, me: boolean) {
  if (mode === "cash") return { trigger: "Record cash", title: "Record a cash payment" };
  if (mode === "code") return { trigger: "Record M-Pesa code", title: "Record an M-Pesa payment" };
  return me
    ? { trigger: "Pay with M-Pesa", title: "Pay with M-Pesa" }
    : { trigger: "Send M-Pesa prompt", title: "Send an M-Pesa prompt" };
}

/**
 * Taking a payment: choose the plan and how many periods, see the price and dates the API
 * quotes, then confirm. Nobody types an amount. Cash and codes are recorded at once; an
 * M-Pesa prompt waits for the phone's answer and says how it went.
 */
export function PayDialog({
  slug,
  who,
  mode,
  personName,
  defaultPhone = "",
  triggerVariant = "primary",
}: {
  slug: string;
  who: Payer;
  mode: PayMode;
  /** Whose membership it is, as the copy should name them ("Wanjiku"). Ignored for "me". */
  personName: string;
  defaultPhone?: string;
  triggerVariant?: "primary" | "ghost" | "quiet";
}) {
  const me = who === "me";
  const confirm = useConfirm();
  const text = titles(mode, me);
  const [open, setOpen] = useState(false);
  const [stage, setStage] = useState<Stage>({ name: "form" });
  const [quote, setQuote] = useState<PaymentQuote | null>(null);
  const [planId, setPlanId] = useState("");
  const [count, setCount] = useState(1);
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [errors, setErrors] = useState<Errors>({});
  const [problem, setProblem] = useState<Problem | null>(null);
  const [quoting, startQuote] = useTransition();
  const [pending, startSubmit] = useTransition();

  function requote(plan: string | null, periods: number) {
    startQuote(async () => {
      const result = await quotePayment(slug, who, { plan, period_count: periods });
      if (!result.ok) {
        setProblem(result.problem);
        return;
      }
      setQuote(result.data);
      if (!plan) setPlanId(result.data.quote?.plan.id ?? result.data.default_plan);
    });
  }

  function reset(next: boolean) {
    setOpen(next);
    if (!next) return;
    setStage({ name: "form" });
    setQuote(null);
    setPlanId("");
    setCount(1);
    setPhone(localPhone(defaultPhone));
    setCode("");
    setErrors({});
    setProblem(null);
    requote(null, 1);
  }

  const plan = quote?.options.find((o) => o.plan.id === planId)?.plan;
  const unit = (plan?.duration_unit ?? "month") as DurationUnit;
  const priced = quote?.quote ?? null;
  const mpesaOff = mode === "prompt" && quote !== null && !quote.mpesa_enabled;
  const payer = me ? "you" : personName;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setProblem(null);
    const found: Errors = {};
    const mpesaCode = mode === "code" ? cleanMpesaCode(code) : null;
    if (mode === "code" && !mpesaCode)
      found.mpesa_receipt = "An M-Pesa code is 10 letters and digits, like SLK4H7XY2Q.";
    if (mode === "prompt" && !me && !phone.trim())
      found.phone_number = "Enter the phone number to prompt.";
    setErrors(found);
    if (Object.keys(found).length || !priced || !plan) return;

    const amount = `KES ${formatKes(priced.amount_kes)}`;
    const what = `${periodsLabel(priced.period_count, plan.duration_count, unit)} of ${plan.name}`;
    const until = formatLongDay(priced.ends_on);
    const ok = await confirm(
      mode === "cash"
        ? {
            title: `Received ${amount} in cash?`,
            body: `Only confirm once you've counted it. This pays for ${what} for ${personName}, up to ${until}, and sends them a receipt.`,
            confirmLabel: `Yes, received ${amount}`,
          }
        : mode === "code"
          ? {
              title: `Record M-Pesa ${mpesaCode}?`,
              body: `Check the M-Pesa message shows ${amount} paid to the gym. This pays for ${what} for ${personName}, up to ${until}.`,
              confirmLabel: "Record payment",
            }
          : {
              title: `Send a ${amount} M-Pesa request?`,
              body: me
                ? `Your phone${phone ? ` (${phone})` : ""} gets an M-Pesa prompt. Enter your PIN to pay for ${what}, up to ${until}.`
                : `${personName}'s phone (${phone}) gets an M-Pesa prompt. Once they enter their PIN, it pays for ${what}, up to ${until}.`,
              confirmLabel: "Send request",
            },
    );
    if (!ok) return;

    startSubmit(async () => {
      const choice = { plan: plan.id, period_count: priced.period_count };
      if (mode === "prompt") {
        const result = await sendPrompt(slug, who, {
          ...choice,
          ...(phone.trim() ? { phone_number: phone.trim() } : {}),
        });
        if (!result.ok) return fail(result.problem);
        setOpen(false);
        setStage({ name: "waiting", payment: result.data, since: Date.now() });
        return;
      }
      const result = await recordPayment(slug, {
        ...choice,
        subscription: (who as { subscription: string }).subscription,
        method: mode === "cash" ? "cash" : "mpesa_code",
        amount_kes: priced.amount_kes,
        ...(mpesaCode ? { mpesa_receipt: mpesaCode } : {}),
      });
      if (!result.ok) return fail(result.problem);
      setOpen(false);
    });
  }

  function fail(next: Problem) {
    const fields = next.errors ?? {};
    setErrors({
      plan: fields.plan?.[0],
      period_count: fields.period_count?.[0],
      phone_number: fields.phone_number?.[0],
      mpesa_receipt: fields.mpesa_receipt?.[0],
    });
    if (!Object.keys(fields).length) setProblem(next);
    // A price change: show the new one. (planId is always set here: submit only gets this
    // far once a plan matching it was found, so the `|| null` side can't happen.)
    /* v8 ignore next */
    requote(planId || null, count);
  }

  return (
    <>
      <FormDialog
        open={open}
        onOpenChange={reset}
        trigger={
          <Button variant={triggerVariant} className="self-start">
            {text.trigger}
          </Button>
        }
        title={text.title}
        description={
          me
            ? "Choose your plan and how long to pay for. Paying early adds to the days you have."
            : `For ${personName}. The price comes from the plan; the dates follow on from what's paid.`
        }
        submitLabel="Continue"
        pendingLabel={mode === "prompt" ? "Sending…" : "Saving…"}
        pending={pending}
        submitDisabled={quoting || !priced || mpesaOff}
        onSubmit={submit}
      >
        {quote && (
          <>
            <Field id="pay-plan" error={errors.plan}>
              <SelectField
                id="pay-plan"
                label="Plan"
                value={planId}
                onChange={(e) => {
                  setPlanId(e.target.value);
                  setCount(1);
                  requote(e.target.value, 1);
                }}
                {...describedBy("pay-plan", errors.plan)}
              >
                {quote.options.map((o) => (
                  <option key={o.plan.id} value={o.plan.id} disabled={!o.available}>
                    {o.plan.name} · KES {formatKes(o.plan.price_kes)}
                    {o.available ? "" : ` (${o.reason.toLowerCase()})`}
                  </option>
                ))}
              </SelectField>
            </Field>
            <Field id="pay-count" error={errors.period_count}>
              <SelectField
                id="pay-count"
                label="How long"
                value={count}
                onChange={(e) => {
                  const next = Number(e.target.value);
                  setCount(next);
                  requote(planId || null, next);
                }}
                {...describedBy("pay-count", errors.period_count)}
              >
                {Array.from({ length: quote.max_periods }, (_, i) => i + 1).map((n) => (
                  <option key={n} value={n}>
                    {plan ? periodsLabel(n, plan.duration_count, unit) : n}
                  </option>
                ))}
              </SelectField>
            </Field>
          </>
        )}

        {mode === "code" && (
          <Field id="pay-code" error={errors.mpesa_receipt}>
            <TextField
              id="pay-code"
              label="M-Pesa code"
              value={code}
              onChange={(e) => setCode(e.target.value)}
              autoCapitalize="characters"
              autoComplete="off"
              placeholder="SLK4H7XY2Q"
              hint="From the M-Pesa message on their phone."
              {...describedBy("pay-code", errors.mpesa_receipt)}
            />
          </Field>
        )}
        {mode === "prompt" && !mpesaOff && (
          <Field id="pay-phone" error={errors.phone_number}>
            <TextField
              id="pay-phone"
              label="M-Pesa phone number"
              type="tel"
              inputMode="tel"
              autoComplete="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="0712 345 678"
              hint={
                me
                  ? defaultPhone
                    ? "Change it to pay from another phone."
                    : "The phone that gets the M-Pesa prompt."
                  : undefined
              }
              {...describedBy("pay-phone", errors.phone_number)}
            />
          </Field>
        )}

        <PriceBox quote={quote} quoting={quoting} unit={unit} payer={payer} />
        {mpesaOff && (
          <Note>
            This gym doesn&apos;t take M-Pesa in the app yet.{" "}
            {me ? "Pay at the front desk." : "Record cash or an M-Pesa code instead."}
          </Note>
        )}
        {problem && <ProblemNotice problem={problem} />}
      </FormDialog>

      {stage.name !== "form" && (
        <PromptStatus
          slug={slug}
          who={who}
          stage={stage}
          setStage={setStage}
          me={me}
          onRetry={() => reset(true)}
        />
      )}
    </>
  );
}

function PriceBox({
  quote,
  quoting,
  unit,
  payer,
}: {
  quote: PaymentQuote | null;
  quoting: boolean;
  unit: DurationUnit;
  payer: string;
}) {
  if (!quote) {
    return <p className="m-0 text-sm text-muted">{quoting ? "Working out the price…" : ""}</p>;
  }
  if (!quote.quote) return <Note>{quote.problem}</Note>;
  const q = quote.quote;
  return (
    <div
      className="flex flex-col gap-1 rounded-xl border border-line bg-field px-4 py-3.5"
      aria-live="polite"
      aria-busy={quoting}
    >
      <span className="eyebrow">Total</span>
      <span className="display text-[34px] leading-none">KES {formatKes(q.amount_kes)}</span>
      <span className="text-sm text-ink-soft">
        {periodsLabel(q.period_count, q.plan.duration_count, unit)} of {q.plan.name}, from{" "}
        {formatDay(q.starts_on)} to {formatLongDay(q.ends_on)}
        {payer === "you" ? "" : ` for ${payer}`}.
      </span>
    </div>
  );
}

function Note({ children }: { children: ReactNode }) {
  return (
    <p className="m-0 rounded-xl border border-amber-edge bg-amber-deep px-3.5 py-2.5 text-[13px] text-amber-soft">
      {children}
    </p>
  );
}

/** After a prompt is sent: waits for the phone, then says how it went. */
function PromptStatus({
  slug,
  who,
  stage,
  setStage,
  me,
  onRetry,
}: {
  slug: string;
  who: Payer;
  stage: Exclude<Stage, { name: "form" }>;
  setStage: (stage: Stage) => void;
  me: boolean;
  onRetry: () => void;
}) {
  const busy = useRef(false);
  useEffect(() => {
    if (stage.name !== "waiting") return;
    const timer = setInterval(async () => {
      if (busy.current) return;
      busy.current = true;
      try {
        const result = await checkPayment(slug, who, stage.payment.id);
        if (!result.ok) return;
        const payment = result.data;
        if (payment.state === "paid") setStage({ name: "paid", payment });
        else if (payment.state === "failed") setStage({ name: "failed", payment });
        else if (Date.now() - stage.since > PROMPT_WAIT_MS) setStage({ name: "slow", payment });
      } finally {
        busy.current = false;
      }
    }, PROMPT_POLL_MS);
    return () => clearInterval(timer);
  }, [slug, who, stage, setStage]);

  const p = stage.payment;
  const phone = localPhone(p.phone_number);
  const content = {
    waiting: {
      title: me ? "Check your phone" : "Waiting for M-Pesa",
      body: me
        ? `Enter your M-Pesa PIN in the prompt on ${phone} to pay KES ${formatKes(p.amount_kes)}.`
        : `A prompt for KES ${formatKes(p.amount_kes)} went to ${phone}. This updates when they enter their PIN.`,
    },
    slow: {
      title: "Still waiting",
      body: "M-Pesa hasn't answered yet. You can close this; the payment shows up as soon as it does.",
    },
    paid: {
      title: "Paid",
      body: `KES ${formatKes(p.amount_kes)} received${p.mpesa_receipt ? ` (M-Pesa ${p.mpesa_receipt})` : ""}.${
        p.covers_to ? ` Paid up to ${formatLongDay(p.covers_to)}.` : ""
      } Receipt ${p.reference}.`,
    },
    failed: {
      title: "Not paid",
      body: p.failure_reason || "M-Pesa didn't take the payment.",
    },
  }[stage.name];

  return (
    <Dialog.Root open onOpenChange={(next) => !next && setStage({ name: "form" })}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-[rgba(5,6,4,.72)]" />
        <Dialog.Content className="fixed top-1/2 left-1/2 z-40 flex w-[calc(100%-32px)] max-w-[460px] -translate-x-1/2 -translate-y-1/2 flex-col gap-4 rounded-[18px] border border-line-strong bg-surface p-7 shadow-[0_24px_60px_rgba(0,0,0,.6)] max-sm:p-5">
          <Dialog.Title className="m-0 display text-[26px]">{content.title}</Dialog.Title>
          <Dialog.Description
            className="m-0 text-sm leading-relaxed text-ink-soft"
            aria-live="polite"
          >
            {content.body}
          </Dialog.Description>
          {stage.name === "waiting" && (
            <div className="h-1.5 overflow-hidden rounded-full bg-line" aria-hidden="true">
              <div className="h-full w-1/3 animate-pulse rounded-full bg-lime" />
            </div>
          )}
          <div className="flex flex-wrap justify-end gap-2.5">
            {stage.name === "failed" && (
              <Button variant="ghost" onClick={onRetry}>
                Try again
              </Button>
            )}
            <Dialog.Close asChild>
              <Button variant={stage.name === "paid" ? "primary" : "ghost"}>
                {stage.name === "paid" ? "Done" : "Close"}
              </Button>
            </Dialog.Close>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
