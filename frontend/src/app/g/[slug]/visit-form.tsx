"use client";

import { type FormEvent, useEffect, useRef, useState, useTransition } from "react";

import { Button, buttonClasses } from "@/components/ui/button";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { SelectField, TextField } from "@/components/ui/field";
import { Card, Heading, KeyValue } from "@/components/ui/primitives";
import { problemCode, problemMessage } from "@/lib/problem";
import { localPhone } from "@/lib/payments";
import { PART_OF_DAY_LABEL, type PartOfDay, visitDayLabel } from "@/lib/visits";

import { requestVisit } from "./visit-actions";

type Fields = { name: string; phone_number: string; preferred_day: string; part_of_day: PartOfDay };
type Errors = Partial<Record<keyof Fields, string>>;

/**
 * "Book a free visit": name, phone, a day and a part of the day. The visitor checks the
 * details in a dialog before anything is sent; the front desk then confirms a time by SMS.
 */
export function VisitForm({
  slug,
  gymName,
  address,
  directions,
  days,
}: {
  slug: string;
  gymName: string;
  address: string;
  directions: string | null;
  days: string[];
}) {
  const empty: Fields = {
    name: "",
    phone_number: "",
    preferred_day: days[0] ?? "",
    part_of_day: "evening",
  };
  const [fields, setFields] = useState<Fields>(empty);
  const [errors, setErrors] = useState<Errors>({});
  const [failure, setFailure] = useState<{ title: string; detail?: string } | null>(null);
  const [sent, setSent] = useState<Fields | null>(null);
  const [pending, startTransition] = useTransition();
  const confirm = useConfirm();
  const trap = useRef<HTMLInputElement>(null);

  const set = (name: keyof Fields) => (value: string) =>
    setFields((f) => ({ ...f, [name]: value }));
  const when = `${visitDayLabel(fields.preferred_day)} · ${PART_OF_DAY_LABEL[fields.part_of_day]}`;
  const where = address ? `${gymName}, ${address}` : gymName;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setFailure(null);
    const missing: Errors = {};
    if (fields.name.trim().length < 2) missing.name = "Tell us your name.";
    if (fields.phone_number.replace(/\D/g, "").length < 9)
      missing.phone_number = "Enter the number we should text, e.g. 0712 345 678.";
    setErrors(missing);
    if (Object.keys(missing).length) return;

    const ok = await confirm({
      title: "Your visit",
      body: (
        <div className="flex flex-col gap-4">
          <KeyValue
            items={[
              ["Name", fields.name.trim()],
              ["Phone", fields.phone_number.trim()],
              ["When", when],
              ["Where", where],
            ]}
          />
          <p className="m-0 text-sm text-muted">
            The front desk will text you to confirm an exact time.
          </p>
        </div>
      ),
      confirmLabel: "Confirm request",
    });
    if (!ok) return;

    startTransition(async () => {
      const result = await requestVisit(slug, { ...fields, website: trap.current?.value ?? "" });
      if (result.ok) {
        setSent({ ...fields, name: result.data.name, phone_number: result.data.phone_number });
        return;
      }
      const fieldErrors: Errors = {};
      for (const [field, messages] of Object.entries(result.problem.errors ?? {})) {
        if (field in empty && messages.length) fieldErrors[field as keyof Fields] = messages[0];
      }
      setErrors(fieldErrors);
      if (!Object.keys(fieldErrors).length) {
        setFailure(
          problemCode(result.problem) === "rate-limited"
            ? { title: "Too many requests", detail: "Please wait a while, or call us instead." }
            : problemMessage(result.problem),
        );
      }
    });
  }

  if (sent) {
    return (
      <VisitRequested
        visit={sent}
        when={when}
        where={where}
        directions={directions}
        onDone={() => {
          setSent(null);
          setFields(empty);
          window.scrollTo({ top: 0 });
        }}
      />
    );
  }

  return (
    <Card className="flex flex-[1_1_380px] flex-col gap-5 p-7 max-sm:p-5">
      <div className="flex flex-col gap-2">
        <Heading size="card" as="h3">
          Book a free visit
        </Heading>
        <p className="m-0 text-[15px] leading-relaxed text-muted">
          Tell us when you&apos;d like to come. The front desk confirms by SMS and shows you around.
        </p>
      </div>
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        <TextField
          id="visit-name"
          label="Your name"
          autoComplete="name"
          value={fields.name}
          onChange={(e) => set("name")(e.target.value)}
          aria-invalid={!!errors.name}
          aria-describedby={errors.name ? "visit-name-error" : undefined}
          required
        />
        <FieldError id="visit-name-error" message={errors.name} />
        <TextField
          id="visit-phone"
          label="Phone number"
          type="tel"
          inputMode="tel"
          autoComplete="tel"
          value={fields.phone_number}
          onChange={(e) => set("phone_number")(e.target.value)}
          aria-invalid={!!errors.phone_number}
          aria-describedby={errors.phone_number ? "visit-phone-error" : undefined}
          required
        />
        <FieldError id="visit-phone-error" message={errors.phone_number} />
        <div className="grid grid-cols-2 gap-3 max-[420px]:grid-cols-1">
          <SelectField
            id="visit-day"
            label="Day"
            value={fields.preferred_day}
            onChange={(e) => set("preferred_day")(e.target.value)}
          >
            {days.map((day) => (
              <option key={day} value={day}>
                {visitDayLabel(day)}
              </option>
            ))}
          </SelectField>
          <SelectField
            id="visit-time"
            label="Time"
            value={fields.part_of_day}
            onChange={(e) => set("part_of_day")(e.target.value)}
          >
            {Object.entries(PART_OF_DAY_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </SelectField>
        </div>
        <FieldError id="visit-day-error" message={errors.preferred_day ?? errors.part_of_day} />
        {/* Spam trap: hidden from people and screen readers; bots that fill it are ignored. */}
        <div aria-hidden="true" className="absolute -left-[9999px] h-px w-px overflow-hidden">
          <label htmlFor="visit-website">Website</label>
          <input ref={trap} id="visit-website" name="website" tabIndex={-1} autoComplete="off" />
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
        <Button type="submit" size="lg" disabled={pending} className="self-start">
          {pending ? "Sending…" : "Request visit"}
        </Button>
      </form>
    </Card>
  );
}

function FieldError({ id, message }: { id: string; message?: string }) {
  if (!message) return null;
  return (
    <p id={id} className="-mt-2 mb-0 text-[13px] text-red-soft">
      {message}
    </p>
  );
}

/** Full-screen confirmation once the request is in. */
function VisitRequested({
  visit,
  when,
  where,
  directions,
  onDone,
}: {
  visit: Fields;
  when: string;
  where: string;
  directions: string | null;
  onDone: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  const first = visit.name.split(" ")[0];
  return (
    <div
      role="status"
      className="fixed inset-0 z-50 flex items-center justify-center overflow-y-auto bg-ground px-6 py-12"
    >
      <div className="flex w-full max-w-[560px] flex-col gap-6">
        <span className="flex size-16 items-center justify-center rounded-full bg-lime text-on-lime">
          <svg
            width="30"
            height="30"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.6"
            aria-hidden="true"
          >
            <path d="M5 12l5 5L20 7" />
          </svg>
        </span>
        <Heading as="h2" size="section" className="text-lime" ref={heading} tabIndex={-1}>
          Visit requested.
        </Heading>
        <p className="m-0 text-lg leading-relaxed text-ink-soft">
          Thanks, {first}. We&apos;ll text {localPhone(visit.phone_number)} to confirm an exact
          time. Bring workout clothes if you&apos;d like to try the floor.
        </p>
        <Card className="p-6">
          <KeyValue
            items={[
              ["Name", visit.name],
              ["When", when],
              ["Where", where],
            ]}
          />
        </Card>
        <div className="flex flex-wrap gap-3">
          <Button size="lg" onClick={onDone}>
            Back to home page
          </Button>
          {directions && (
            <a
              href={directions}
              target="_blank"
              rel="noreferrer"
              className={buttonClasses("ghost", "lg")}
            >
              Get directions
            </a>
          )}
        </div>
      </div>
    </div>
  );
}
