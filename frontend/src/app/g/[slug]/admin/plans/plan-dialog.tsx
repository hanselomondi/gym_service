"use client";

import { type FormEvent, useState, useTransition } from "react";

import { Button } from "@/components/ui/button";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { SelectField, TextField } from "@/components/ui/field";
import { describedBy, Field, FormDialog } from "@/components/ui/form-dialog";
import { ProblemNotice } from "@/components/ui/problem-notice";
import type { Plan, PlanRequest } from "@/lib/api";
import { fieldErrorsFrom } from "@/lib/onboarding";
import type { Problem } from "@/lib/problem";
import { CATEGORY_LABEL, type DurationUnit, formatKes, perDuration } from "@/lib/subscriptions";

import { savePlan } from "./actions";

type Values = {
  name: string;
  description: string;
  category: string;
  duration_count: string;
  duration_unit: DurationUnit;
  price_kes: string;
  max_seats: string;
  student: boolean;
  graduates_to: string;
  is_public: boolean;
};

type Errors = Partial<Record<keyof Values, string>>;

function valuesFrom(plan: Plan | null): Values {
  return {
    name: plan?.name ?? "",
    description: plan?.description ?? "",
    category: plan?.category ?? "standard",
    duration_count: String(plan?.duration_count ?? 1),
    duration_unit: (plan?.duration_unit as DurationUnit) ?? "month",
    price_kes: plan ? String(plan.price_kes) : "",
    max_seats: String(plan?.max_seats ?? 1),
    student: plan?.eligibility === "student",
    graduates_to: plan?.graduates_to ?? "",
    is_public: plan?.is_public ?? true,
  };
}

function check(values: Values): Errors {
  const errors: Errors = {};
  if (!values.name.trim()) errors.name = "Give the plan a name.";
  if (!/^\d+$/.test(values.duration_count) || Number(values.duration_count) < 1)
    errors.duration_count = "A whole number, 1 or more.";
  if (!/^\d+$/.test(values.price_kes)) errors.price_kes = "Whole shillings, e.g. 3500.";
  if (!/^\d+$/.test(values.max_seats) || Number(values.max_seats) < 1)
    errors.max_seats = "1 or more.";
  if (values.student && !values.graduates_to)
    errors.graduates_to = "Choose where people go when they stop qualifying.";
  if (values.student && Number(values.max_seats) > 1)
    errors.max_seats = "Student plans cover one person.";
  return errors;
}

/**
 * Create or edit a plan. Changing an existing plan's price asks first, because everyone on
 * it pays the new price from their next renewal.
 */
export function PlanDialog({
  slug,
  plan,
  graduationOptions,
  trigger,
}: {
  slug: string;
  plan: Plan | null;
  /** Active plans open to anyone: where a student plan can graduate people to. */
  graduationOptions: Array<Pick<Plan, "id" | "name">>;
  trigger: React.ReactNode;
}) {
  const confirm = useConfirm();
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<Values>(() => valuesFrom(plan));
  const [errors, setErrors] = useState<Errors>({});
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();
  const options = graduationOptions.filter((o) => o.id !== plan?.id);

  function set<K extends keyof Values>(key: K, value: Values[K]) {
    setValues((v) => ({ ...v, [key]: value }));
    setErrors((e) => ({ ...e, [key]: undefined }));
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const found = check(values);
    setErrors(found);
    setProblem(null);
    if (Object.keys(found).length) return;

    const price = Number(values.price_kes);
    const count = Number(values.duration_count);
    if (plan && price !== plan.price_kes) {
      const ok = await confirm({
        title: `Change ${plan.name}'s price?`,
        body: (
          <>
            From KES {formatKes(plan.price_kes)} to KES {formatKes(price)}{" "}
            {perDuration(count, values.duration_unit)}. Nobody&apos;s current period changes.{" "}
            {plan.subscriber_count > 0
              ? `The ${plan.subscriber_count} ${plan.subscriber_count === 1 ? "person" : "people"} on it pay the new price from their next renewal.`
              : "Nobody is on this plan yet."}
          </>
        ),
        confirmLabel: "Change price",
      });
      if (!ok) return;
    }

    const body: PlanRequest = {
      name: values.name.trim(),
      description: values.description.trim(),
      category: values.student ? "student" : (values.category as PlanRequest["category"]),
      duration_count: count,
      duration_unit: values.duration_unit,
      price_kes: price,
      max_seats: Number(values.max_seats),
      eligibility: values.student ? "student" : "",
      graduates_to: values.student ? values.graduates_to : null,
      is_public: values.is_public,
    };
    startTransition(async () => {
      const result = await savePlan(slug, plan?.id ?? null, body);
      if (!result.ok) {
        const fields = fieldErrorsFrom(result.problem.errors) as Errors;
        setErrors(fields);
        if (!Object.keys(fields).length) setProblem(result.problem);
        return;
      }
      setOpen(false);
      if (!plan) setValues(valuesFrom(null));
    });
  }

  return (
    <FormDialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) {
          setValues(valuesFrom(plan));
          setErrors({});
          setProblem(null);
        }
      }}
      trigger={trigger}
      title={plan ? `Edit ${plan.name}` : "New plan"}
      description={
        plan
          ? "Changes apply from now on. Periods people have already paid for keep their price."
          : "What you sell: how long it lasts, what it costs and how many people it covers."
      }
      submitLabel={plan ? "Save changes" : "Create plan"}
      pending={pending}
      onSubmit={submit}
    >
      <Field id="plan-name" error={errors.name}>
        <TextField
          id="plan-name"
          label="Name"
          value={values.name}
          onChange={(e) => set("name", e.target.value)}
          {...describedBy("plan-name", errors.name)}
        />
      </Field>
      <Field id="plan-description" error={errors.description}>
        <TextField
          id="plan-description"
          label="Description (optional)"
          placeholder="e.g. Full gym floor and every class."
          value={values.description}
          onChange={(e) => set("description", e.target.value)}
        />
      </Field>
      <div className="grid grid-cols-[1fr_1fr_1.2fr] gap-4 max-sm:grid-cols-2">
        <Field id="plan-price" error={errors.price_kes}>
          <TextField
            id="plan-price"
            label="Price (KES)"
            inputMode="numeric"
            value={values.price_kes}
            onChange={(e) => set("price_kes", e.target.value.replace(/[^\d]/g, ""))}
            {...describedBy("plan-price", errors.price_kes)}
          />
        </Field>
        <Field id="plan-duration" error={errors.duration_count}>
          <TextField
            id="plan-duration"
            label="Lasts"
            inputMode="numeric"
            value={values.duration_count}
            onChange={(e) => set("duration_count", e.target.value.replace(/[^\d]/g, ""))}
            {...describedBy("plan-duration", errors.duration_count)}
          />
        </Field>
        <SelectField
          id="plan-unit"
          label="Unit"
          value={values.duration_unit}
          onChange={(e) => set("duration_unit", e.target.value as DurationUnit)}
        >
          <option value="month">Months</option>
          <option value="week">Weeks</option>
          <option value="day">Days</option>
        </SelectField>
      </div>
      <div className="grid grid-cols-2 gap-4 max-sm:grid-cols-1">
        <SelectField
          id="plan-category"
          label="Category (for reports)"
          value={values.student ? "student" : values.category}
          disabled={values.student}
          onChange={(e) => set("category", e.target.value)}
        >
          {Object.entries(CATEGORY_LABEL).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </SelectField>
        <Field id="plan-seats" error={errors.max_seats}>
          <TextField
            id="plan-seats"
            label="People covered"
            inputMode="numeric"
            value={values.max_seats}
            onChange={(e) => set("max_seats", e.target.value.replace(/[^\d]/g, ""))}
            hint="Including the person who pays."
            {...describedBy("plan-seats", errors.max_seats)}
          />
        </Field>
      </div>
      <label className="flex items-start gap-3 text-sm text-ink-soft">
        <input
          type="checkbox"
          checked={values.student}
          onChange={(e) => set("student", e.target.checked)}
          className="mt-0.5 size-4 accent-lime"
        />
        <span>
          <span className="font-semibold text-ink">Student plan.</span> Needs a valid student ID, or
          a national ID showing the person is under the gym&apos;s age limit.
        </span>
      </label>
      {values.student && (
        <Field id="plan-graduates-to" error={errors.graduates_to}>
          <SelectField
            id="plan-graduates-to"
            label="When they stop qualifying, renew them on"
            value={values.graduates_to}
            onChange={(e) => set("graduates_to", e.target.value)}
            {...describedBy("plan-graduates-to", errors.graduates_to)}
          >
            <option value="">Choose a plan…</option>
            {options.map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
              </option>
            ))}
          </SelectField>
        </Field>
      )}
      <label className="flex items-start gap-3 text-sm text-ink-soft">
        <input
          type="checkbox"
          checked={values.is_public}
          onChange={(e) => set("is_public", e.target.checked)}
          className="mt-0.5 size-4 accent-lime"
        />
        <span>Show on the gym&apos;s public site</span>
      </label>
      {problem && <ProblemNotice problem={problem} />}
    </FormDialog>
  );
}

/** The "New plan" button with its dialog. */
export function NewPlanButton(props: Omit<Parameters<typeof PlanDialog>[0], "plan" | "trigger">) {
  return <PlanDialog {...props} plan={null} trigger={<Button>New plan</Button>} />;
}
