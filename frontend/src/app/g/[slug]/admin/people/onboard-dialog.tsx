"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { useRouter } from "next/navigation";
import { type FormEvent, type ReactNode, useState, useTransition } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/cn";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { SelectField, TextField } from "@/components/ui/field";
import { ProblemNotice } from "@/components/ui/problem-notice";
import {
  type Channel,
  CHANNEL_LABEL,
  checkOnboardForm,
  type FieldErrors,
  fieldErrorsFrom,
  type OnboardValues,
  type Role,
  ROLE_LABEL,
  ROLE_WORD,
} from "@/lib/onboarding";
import type { Problem } from "@/lib/problem";

import { onboardPerson } from "./actions";

const EMPTY: Omit<OnboardValues, "role"> = {
  first_name: "",
  last_name: "",
  phone_number: "",
  email: "",
  channel: "sms",
};

/**
 * "Onboard person": a form in a dialog, then a confirmation that says who gets what
 * message, then the new person's detail panel.
 */
export function OnboardDialog({
  slug,
  gymName,
  defaultRole,
}: {
  slug: string;
  gymName: string;
  defaultRole: Role;
}) {
  const router = useRouter();
  const confirm = useConfirm();
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<OnboardValues>({ ...EMPTY, role: defaultRole });
  const [errors, setErrors] = useState<FieldErrors>({});
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();

  function reset() {
    setValues({ ...EMPTY, role: defaultRole });
    setErrors({});
    setProblem(null);
  }

  function set<K extends keyof OnboardValues>(key: K, value: OnboardValues[K]) {
    setValues((v) => ({ ...v, [key]: value }));
    // A new contact can also fix "nothing to send to" on the channel.
    setErrors((e) => ({ ...e, [key]: undefined, channel: undefined }));
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const found = checkOnboardForm(values);
    setErrors(found);
    setProblem(null);
    if (Object.keys(found).length) return;

    const first = values.first_name.trim();
    const name = `${first} ${values.last_name.trim()}`;
    const to = values.channel === "sms" ? values.phone_number.trim() : values.email.trim();
    const ok = await confirm({
      title: `Onboard ${name}?`,
      body: (
        <div className="flex flex-col gap-2.5">
          <p className="m-0">
            {first} joins {gymName} as a{/^[aeiou]/.test(ROLE_WORD[values.role]) ? "n" : ""}{" "}
            {ROLE_WORD[values.role]}. We&apos;ll send a set-password link by{" "}
            {CHANNEL_LABEL[values.channel]} to <span className="font-mono text-ink">{to}</span>. It
            works for 48 hours.
          </p>
          <p className="m-0 text-sm text-muted">
            If {first} already has an account, for example at another gym, they&apos;re added
            straight away and told by {CHANNEL_LABEL[values.channel]} instead.
          </p>
        </div>
      ),
      confirmLabel: "Onboard and send",
    });
    if (!ok) return;

    startTransition(async () => {
      const result = await onboardPerson(slug, {
        first_name: values.first_name.trim(),
        last_name: values.last_name.trim(),
        phone_number: values.phone_number.trim(),
        email: values.email.trim(),
        role: values.role,
        channel: values.channel,
      });
      if (!result.ok) {
        const fields = fieldErrorsFrom(result.problem.errors);
        setErrors(fields);
        if (!Object.keys(fields).length) setProblem(result.problem);
        return;
      }
      setOpen(false);
      reset();
      router.push(`/g/${slug}/admin/people?person=${result.id}`, { scroll: false });
    });
  }

  return (
    <Dialog.Root
      open={open}
      onOpenChange={(next) => {
        if (pending) return;
        setOpen(next);
        if (!next) reset();
      }}
    >
      <Dialog.Trigger asChild>
        <Button>Onboard person</Button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-[rgba(5,6,4,.72)]" />
        <Dialog.Content className="fixed top-1/2 left-1/2 z-40 flex max-h-[calc(100dvh-32px)] w-[calc(100%-32px)] max-w-[560px] -translate-x-1/2 -translate-y-1/2 flex-col gap-5 overflow-y-auto rounded-[18px] border border-line-strong bg-surface p-7 shadow-[0_24px_60px_rgba(0,0,0,.6)] max-sm:p-5">
          <div className="flex flex-col gap-1.5">
            <Dialog.Title className="m-0 display text-[26px]">Onboard a person</Dialog.Title>
            <Dialog.Description className="m-0 text-sm leading-relaxed text-ink-soft">
              They get a link to set their password. Their phone number is their username, or their
              email if you only give an email.
            </Dialog.Description>
          </div>

          <form noValidate onSubmit={submit} className="flex flex-col gap-4">
            <div className="grid grid-cols-2 gap-4 max-sm:grid-cols-1">
              <Field id="onboard-first-name" error={errors.first_name}>
                <TextField
                  id="onboard-first-name"
                  aria-describedby={errors.first_name ? "onboard-first-name-error" : undefined}
                  label="First name"
                  autoComplete="off"
                  value={values.first_name}
                  onChange={(e) => set("first_name", e.target.value)}
                  aria-invalid={!!errors.first_name}
                />
              </Field>
              <Field id="onboard-last-name" error={errors.last_name}>
                <TextField
                  id="onboard-last-name"
                  aria-describedby={errors.last_name ? "onboard-last-name-error" : undefined}
                  label="Last name"
                  autoComplete="off"
                  value={values.last_name}
                  onChange={(e) => set("last_name", e.target.value)}
                  aria-invalid={!!errors.last_name}
                />
              </Field>
            </div>
            <Field id="onboard-phone" error={errors.phone_number}>
              <TextField
                id="onboard-phone"
                aria-describedby={errors.phone_number ? "onboard-phone-error" : undefined}
                label="Phone number"
                type="tel"
                inputMode="tel"
                autoComplete="off"
                placeholder="0712 345 678"
                value={values.phone_number}
                onChange={(e) => set("phone_number", e.target.value)}
                aria-invalid={!!errors.phone_number}
              />
            </Field>
            <Field id="onboard-email" error={errors.email}>
              <TextField
                id="onboard-email"
                aria-describedby={errors.email ? "onboard-email-error" : undefined}
                label="Email (optional)"
                type="email"
                autoComplete="off"
                value={values.email}
                onChange={(e) => set("email", e.target.value)}
                aria-invalid={!!errors.email}
              />
            </Field>
            <Field id="onboard-role" error={errors.role}>
              <SelectField
                id="onboard-role"
                label="Role in this gym"
                value={values.role}
                onChange={(e) => set("role", e.target.value as Role)}
              >
                {(Object.keys(ROLE_LABEL) as Role[]).map((role) => (
                  <option key={role} value={role}>
                    {ROLE_LABEL[role]}
                  </option>
                ))}
              </SelectField>
            </Field>
            <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
              <legend className="mb-2 text-[13px] font-semibold text-ink-soft">
                Send the link by
              </legend>
              <div className="flex flex-wrap gap-2.5">
                {(["sms", "email"] as Channel[]).map((channel) => (
                  <label
                    key={channel}
                    className={cn(
                      "inline-flex min-h-11 cursor-pointer items-center gap-2.5 rounded-full border-[1.5px] px-4.5 text-sm font-semibold has-focus-visible:outline-2 has-focus-visible:outline-lime",
                      values.channel === channel
                        ? "border-lime bg-lime-deep text-lime"
                        : "border-line-strong text-ink-soft hover:border-lime",
                    )}
                  >
                    <input
                      type="radio"
                      name="channel"
                      value={channel}
                      checked={values.channel === channel}
                      onChange={() => set("channel", channel)}
                      className="accent-lime"
                    />
                    {channel === "sms" ? "SMS" : "Email"}
                  </label>
                ))}
              </div>
              {errors.channel && (
                <FieldError id="onboard-channel-error">{errors.channel}</FieldError>
              )}
            </fieldset>

            {problem && <ProblemNotice problem={problem} />}

            <div className="mt-1 flex flex-wrap justify-end gap-2.5">
              <Dialog.Close asChild>
                <Button variant="ghost" disabled={pending}>
                  Cancel
                </Button>
              </Dialog.Close>
              <Button type="submit" disabled={pending}>
                {pending ? "Onboarding…" : "Continue"}
              </Button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function Field({ id, error, children }: { id: string; error?: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      {children}
      {error && <FieldError id={`${id}-error`}>{error}</FieldError>}
    </div>
  );
}

function FieldError({ id, children }: { id: string; children: ReactNode }) {
  return (
    <p id={id} className="m-0 text-xs font-semibold text-red-soft">
      {children}
    </p>
  );
}
