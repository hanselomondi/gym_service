"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState, useTransition } from "react";

import { saveEvent } from "@/app/g/[slug]/event-actions";
import { Button } from "@/components/ui/button";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { TextAreaField, TextField } from "@/components/ui/field";
import { describedBy, Field, FormDialog } from "@/components/ui/form-dialog";
import { ProblemNotice } from "@/components/ui/problem-notice";
import type { Event as GymEvent, EventRequest } from "@/lib/api";
import { fromLocalInput, toLocalInput } from "@/lib/events";
import { fieldErrorsFrom } from "@/lib/onboarding";
import type { Problem } from "@/lib/problem";
import { formatKes } from "@/lib/subscriptions";

type Values = {
  title: string;
  description: string;
  location: string;
  starts_at: string;
  ends_at: string;
  registration_closes_at: string;
  capacity: string;
  price_kes: string;
  is_featured: boolean;
};

type Errors = Partial<Record<keyof Values, string>>;

function valuesFrom(event: GymEvent | null): Values {
  return {
    title: event?.title ?? "",
    description: event?.description ?? "",
    location: event?.location ?? "",
    starts_at: toLocalInput(event?.starts_at),
    ends_at: toLocalInput(event?.ends_at),
    registration_closes_at: toLocalInput(event?.registration_closes_at),
    capacity: event?.capacity ? String(event.capacity) : "",
    price_kes: String(event?.price_kes ?? 0),
    is_featured: event?.is_featured ?? false,
  };
}

function check(values: Values): Errors {
  const errors: Errors = {};
  if (!values.title.trim()) errors.title = "Give the event a name.";
  if (!values.starts_at) errors.starts_at = "When does it start?";
  if (!values.ends_at) errors.ends_at = "When does it end?";
  else if (values.starts_at && values.ends_at <= values.starts_at)
    errors.ends_at = "It has to end after it starts.";
  if (
    values.registration_closes_at &&
    values.ends_at &&
    values.registration_closes_at > values.ends_at
  )
    errors.registration_closes_at = "Registration can't close after the event ends.";
  if (values.capacity && Number(values.capacity) < 1)
    errors.capacity = "1 or more, or leave it empty.";
  return errors;
}

/**
 * Create or edit an event. New events start as drafts that members don't see until they're
 * published. Once someone has a spot, the API refuses price changes and says why.
 */
export function EventDialog({
  slug,
  event,
  trigger,
}: {
  slug: string;
  event: GymEvent | null;
  trigger: React.ReactNode;
}) {
  const router = useRouter();
  const confirm = useConfirm();
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<Values>(() => valuesFrom(event));
  const [errors, setErrors] = useState<Errors>({});
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();

  function set<K extends keyof Values>(key: K, value: Values[K]) {
    setValues((v) => ({ ...v, [key]: value }));
    setErrors((e) => ({ ...e, [key]: undefined }));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const found = check(values);
    setErrors(found);
    setProblem(null);
    if (Object.keys(found).length) return;

    const capacity = values.capacity ? Number(values.capacity) : null;
    if (event && event.going_count > 0 && capacity !== event.capacity) {
      const ok = await confirm({
        title: `Change the number of spots at ${event.title}?`,
        body: `${event.going_count} ${event.going_count === 1 ? "person has" : "people have"} a spot already. Nobody loses theirs.`,
        confirmLabel: "Change spots",
      });
      if (!ok) return;
    }

    const body: EventRequest = {
      title: values.title.trim(),
      description: values.description.trim(),
      location: values.location.trim(),
      starts_at: fromLocalInput(values.starts_at),
      ends_at: fromLocalInput(values.ends_at),
      registration_closes_at: values.registration_closes_at
        ? fromLocalInput(values.registration_closes_at)
        : null,
      capacity,
      price_kes: Number(values.price_kes || 0),
      is_featured: values.is_featured,
    };
    startTransition(async () => {
      const result = await saveEvent(slug, event?.id ?? null, body);
      if (!result.ok) {
        const fields = fieldErrorsFrom(result.problem.errors) as Errors;
        setErrors(fields);
        if (!Object.keys(fields).length) setProblem(result.problem);
        return;
      }
      setOpen(false);
      if (!event) router.push(`/admin/events/${result.data.id}`);
    });
  }

  const price = Number(values.price_kes || 0);
  return (
    <FormDialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) {
          setValues(valuesFrom(event));
          setErrors({});
          setProblem(null);
        }
      }}
      trigger={trigger}
      title={event ? `Edit ${event.title}` : "New event"}
      description={
        event
          ? "Members see the changes straight away."
          : "It's saved as a draft. Members see it once you publish it."
      }
      submitLabel={event ? "Save changes" : "Save draft"}
      pending={pending}
      onSubmit={submit}
    >
      <Field id="event-title" error={errors.title}>
        <TextField
          id="event-title"
          label="Name"
          placeholder="e.g. Ngong Hills hike"
          maxLength={80}
          value={values.title}
          onChange={(e) => set("title", e.target.value)}
          {...describedBy("event-title", errors.title)}
        />
      </Field>
      <Field id="event-description" error={errors.description}>
        <TextAreaField
          id="event-description"
          label="What's it about? (optional)"
          rows={3}
          maxLength={2000}
          value={values.description}
          onChange={(e) => set("description", e.target.value)}
        />
      </Field>
      <Field id="event-location" error={errors.location}>
        <TextField
          id="event-location"
          label="Where (optional)"
          placeholder="e.g. Meet at the gym"
          maxLength={120}
          value={values.location}
          onChange={(e) => set("location", e.target.value)}
        />
      </Field>
      <div className="grid grid-cols-2 gap-4 max-sm:grid-cols-1">
        <Field id="event-starts" error={errors.starts_at}>
          <TextField
            id="event-starts"
            label="Starts"
            type="datetime-local"
            value={values.starts_at}
            onChange={(e) => set("starts_at", e.target.value)}
            {...describedBy("event-starts", errors.starts_at)}
          />
        </Field>
        <Field id="event-ends" error={errors.ends_at}>
          <TextField
            id="event-ends"
            label="Ends"
            type="datetime-local"
            hint="A challenge can run for weeks."
            value={values.ends_at}
            onChange={(e) => set("ends_at", e.target.value)}
            {...describedBy("event-ends", errors.ends_at)}
          />
        </Field>
      </div>
      <Field id="event-closes" error={errors.registration_closes_at}>
        <TextField
          id="event-closes"
          label="Registration closes (optional)"
          type="datetime-local"
          hint="Leave empty to close it when the event starts."
          value={values.registration_closes_at}
          onChange={(e) => set("registration_closes_at", e.target.value)}
          {...describedBy("event-closes", errors.registration_closes_at)}
        />
      </Field>
      <div className="grid grid-cols-2 gap-4">
        <Field id="event-price" error={errors.price_kes}>
          <TextField
            id="event-price"
            label="Price (KES)"
            inputMode="numeric"
            hint={
              price === 0
                ? "0 means free for members."
                : `Paid with M-Pesa: KES ${formatKes(price)}.`
            }
            value={values.price_kes}
            disabled={Boolean(event && event.going_count > 0)}
            onChange={(e) => set("price_kes", e.target.value.replace(/[^\d]/g, ""))}
            {...describedBy("event-price", errors.price_kes)}
          />
        </Field>
        <Field id="event-capacity" error={errors.capacity}>
          <TextField
            id="event-capacity"
            label="Spots (optional)"
            inputMode="numeric"
            hint="Leave empty for no limit."
            value={values.capacity}
            onChange={(e) => set("capacity", e.target.value.replace(/[^\d]/g, ""))}
            {...describedBy("event-capacity", errors.capacity)}
          />
        </Field>
      </div>
      <label className="flex items-start gap-3 text-sm text-ink-soft">
        <input
          type="checkbox"
          checked={values.is_featured}
          onChange={(e) => set("is_featured", e.target.checked)}
          className="mt-0.5 size-4 accent-lime"
        />
        <span>
          <span className="font-semibold text-ink">Feature it.</span> It leads the list on the
          gym&apos;s site and in the app.
        </span>
      </label>
      {problem && <ProblemNotice problem={problem} />}
    </FormDialog>
  );
}

/** The "New event" button with its dialog. */
export function NewEventButton({ slug }: { slug: string }) {
  return <EventDialog slug={slug} event={null} trigger={<Button>New event</Button>} />;
}
