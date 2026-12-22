"use client";

import { type FormEvent, useEffect, useState, useTransition } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/cn";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { SelectField, TextAreaField, TextField } from "@/components/ui/field";
import { describedBy, Field } from "@/components/ui/form-dialog";
import { Card, Eyebrow } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { fromLocalInput } from "@/lib/events";
import {
  type Allowance,
  allowanceLeftPercent,
  type Audience,
  AUDIENCES,
  type Campaign,
  campaignSmsText,
  confirmBody,
  type Reach,
  smsNote,
  smsParts,
} from "@/lib/notifications";
import { fieldErrorsFrom } from "@/lib/onboarding";
import type { Problem } from "@/lib/problem";
import { CATEGORY_LABEL } from "@/lib/subscriptions";
import { formatWhen } from "@/lib/visits";

import { countReach, sendCampaign } from "./actions";

type Values = {
  audience: Audience;
  plan_category: string;
  within_days: string;
  event: string;
  title: string;
  body: string;
  sms: boolean;
  when: "now" | "later";
  send_at: string;
};

type Errors = Partial<Record<keyof Values, string>>;

const EMPTY: Values = {
  audience: "active_members",
  plan_category: "student",
  within_days: "7",
  event: "",
  title: "",
  body: "",
  sms: false,
  when: "now",
  send_at: "",
};

function check(values: Values): Errors {
  const errors: Errors = {};
  if (!values.title.trim()) errors.title = "Give it a title.";
  if (!values.body.trim()) errors.body = "Write the message.";
  if (values.audience === "event" && !values.event) errors.event = "Pick the event.";
  if (values.when === "later" && !values.send_at) errors.send_at = "When should it go?";
  return errors;
}

function target(values: Values) {
  return {
    audience: values.audience,
    ...(values.audience === "plan_category"
      ? { plan_category: values.plan_category as "student" }
      : {}),
    ...(values.audience === "expiring" ? { within_days: Number(values.within_days) } : {}),
    ...(values.audience === "event" ? { event: values.event || null } : {}),
  };
}

/**
 * The composer: who gets it, the title and message, whether it also goes by SMS (within
 * the month's allowance), and now or later. Counts come from the API as the form changes;
 * sending asks first, and says how many people and SMS it will take.
 */
export function Composer({
  slug,
  gymName,
  allowance,
  events,
}: {
  slug: string;
  gymName: string;
  allowance: Allowance;
  events: Array<{ id: string; title: string }>;
}) {
  const confirm = useConfirm();
  const [values, setValues] = useState<Values>(EMPTY);
  const [errors, setErrors] = useState<Errors>({});
  const [problem, setProblem] = useState<Problem | null>(null);
  const [counted, setReach] = useState<Reach | null>(null);
  const [done, setDone] = useState<Campaign | null>(null);
  const [pending, startTransition] = useTransition();

  function set<K extends keyof Values>(key: K, value: Values[K]) {
    setValues((v) => ({ ...v, [key]: value }));
    setErrors((e) => ({ ...e, [key]: undefined }));
  }

  const { audience, plan_category, within_days, event, body } = values;
  useEffect(() => {
    if (audience === "event" && !event) return;
    let stale = false;
    const timer = setTimeout(async () => {
      const result = await countReach(slug, {
        ...target({ ...EMPTY, audience, plan_category, within_days, event }),
        body,
      });
      if (!stale && result.ok) setReach(result.data);
    }, 350);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [slug, audience, plan_category, within_days, event, body]);

  const reach = values.audience === "event" && !values.event ? null : counted;
  const smsText = campaignSmsText(gymName, values.body);
  const parts = values.body ? smsParts(smsText) : 0;
  const people = reach?.people ?? 0;
  const meter = reach?.allowance ?? allowance;
  const note = smsNote(
    reach ?? { by_sms: 0, sms_parts: 0, sms_fits: true, allowance: meter },
    values.sms,
  );
  const smsToSend = values.sms && reach?.sms_fits ? reach.sms_parts : 0;

  async function submit(e: FormEvent) {
    e.preventDefault();
    const found = check(values);
    setErrors(found);
    setProblem(null);
    if (Object.keys(found).length) return;

    const later = values.when === "later" ? fromLocalInput(values.send_at) : null;
    const ok = await confirm({
      title: later ? "Schedule this message?" : "Send this now?",
      body: confirmBody({ people, sms: smsToSend, later: later && formatWhen(later) }),
      confirmLabel: later ? "Schedule" : "Send now",
    });
    if (!ok) return;

    startTransition(async () => {
      const result = await sendCampaign(slug, {
        ...target(values),
        title: values.title.trim(),
        body: values.body.trim(),
        sms: values.sms,
        send_at: later,
      });
      if (!result.ok) {
        const fields = fieldErrorsFrom(result.problem.errors) as Errors;
        setErrors(fields);
        if (!Object.keys(fields).length) setProblem(result.problem);
        return;
      }
      setDone(result.data);
      setValues(EMPTY);
    });
  }

  return (
    <>
      {done && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-3 rounded-[14px] border border-lime-edge bg-lime-deep px-5.5 py-4.5 text-lime"
        >
          <span>
            {done.state === "scheduled"
              ? `Scheduled for ${formatWhen(done.send_at)}.`
              : `Sent to ${done.recipients} ${done.recipients === 1 ? "person" : "people"}${
                  done.sms_sent ? `, ${done.sms_sent} by SMS` : ""
                }.`}
            {done.sms_note && ` ${done.sms_note}`}
          </span>
          <Button variant="quiet" onClick={() => setDone(null)}>
            Write another
          </Button>
        </div>
      )}

      <div className="flex flex-wrap items-start gap-7">
        <Card className="min-w-0 flex-[999_1_520px] p-7 max-sm:p-5">
          <form
            noValidate
            onSubmit={submit}
            className="flex flex-col gap-5.5"
            aria-label="New notification"
          >
            <fieldset className="m-0 flex flex-col gap-2.5 border-0 p-0">
              <legend className="mb-2.5 text-[13px] font-semibold text-ink-soft">
                Who gets it
              </legend>
              <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-2">
                {AUDIENCES.map((a) => (
                  <label
                    key={a.value}
                    className={cn(
                      "flex min-h-12 cursor-pointer items-center gap-3 rounded-xl border-[1.5px] px-4 text-sm",
                      values.audience === a.value
                        ? "border-lime bg-lime-deep"
                        : "border-line-strong hover:border-lime",
                    )}
                  >
                    <input
                      type="radio"
                      name="audience"
                      value={a.value}
                      checked={values.audience === a.value}
                      onChange={() => set("audience", a.value)}
                      className="size-4 accent-lime"
                    />
                    {a.label}
                  </label>
                ))}
              </div>
            </fieldset>

            {values.audience === "plan_category" && (
              <SelectField
                id="campaign-category"
                label="Type of plan"
                value={values.plan_category}
                onChange={(e) => set("plan_category", e.target.value)}
              >
                {Object.entries(CATEGORY_LABEL).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </SelectField>
            )}
            {values.audience === "expiring" && (
              <SelectField
                id="campaign-within"
                label="Plan ends within"
                value={values.within_days}
                onChange={(e) => set("within_days", e.target.value)}
              >
                {[3, 7, 14, 30].map((d) => (
                  <option key={d} value={d}>
                    {d} days
                  </option>
                ))}
              </SelectField>
            )}
            {values.audience === "event" && (
              <Field id="campaign-event" error={errors.event}>
                <SelectField
                  id="campaign-event"
                  label="Event"
                  value={values.event}
                  onChange={(e) => set("event", e.target.value)}
                  {...describedBy("campaign-event", errors.event)}
                >
                  <option value="">
                    {events.length ? "Pick an event" : "No published events coming up"}
                  </option>
                  {events.map((ev) => (
                    <option key={ev.id} value={ev.id}>
                      {ev.title}
                    </option>
                  ))}
                </SelectField>
              </Field>
            )}

            <Field id="campaign-title" error={errors.title}>
              <TextField
                id="campaign-title"
                label="Title"
                maxLength={80}
                placeholder="e.g. Closed on Jamhuri Day"
                value={values.title}
                onChange={(e) => set("title", e.target.value)}
                {...describedBy("campaign-title", errors.title)}
              />
            </Field>
            <Field id="campaign-body" error={errors.body}>
              <TextAreaField
                id="campaign-body"
                label="Message"
                rows={4}
                maxLength={640}
                value={values.body}
                onChange={(e) => set("body", e.target.value)}
                aria-describedby={errors.body ? "campaign-body-error" : "campaign-body-count"}
                aria-invalid={!!errors.body}
              />
              <span id="campaign-body-count" className="font-mono text-xs text-faint">
                {values.body.length} / 640 · as SMS: {parts} {parts === 1 ? "part" : "parts"}
              </span>
            </Field>

            <div className="flex flex-col gap-2.5 rounded-[14px] border border-line bg-field p-4">
              <label className="flex items-start gap-3 text-sm">
                <input
                  type="checkbox"
                  checked={values.sms}
                  onChange={(e) => set("sms", e.target.checked)}
                  className="mt-0.5 size-4 accent-lime"
                />
                <span>
                  <span className="font-semibold">Also send by SMS.</span>{" "}
                  <span className="text-ink-soft">It always goes to the inbox and by push.</span>
                </span>
              </label>
              <div className="flex justify-between text-sm">
                <span>Campaign SMS this month</span>
                <span className="font-mono">
                  {meter.left} of {meter.allowance} left
                </span>
              </div>
              <div
                role="meter"
                aria-label="Campaign SMS left this month"
                aria-valuemin={0}
                aria-valuemax={meter.allowance}
                aria-valuenow={meter.left}
                className="h-2.5 rounded-full bg-line"
              >
                <div
                  className="h-full rounded-full bg-lime"
                  style={{ width: `${allowanceLeftPercent(meter)}%` }}
                />
              </div>
              <span
                className={cn(
                  "text-[13px] leading-normal",
                  note.tone === "warn" ? "text-amber" : "text-muted",
                )}
              >
                {note.text}
              </span>
            </div>

            <fieldset className="m-0 flex flex-col gap-2.5 border-0 p-0">
              <legend className="mb-2.5 text-[13px] font-semibold text-ink-soft">When</legend>
              <div className="flex flex-wrap gap-5 text-sm">
                {(["now", "later"] as const).map((w) => (
                  <label key={w} className="flex min-h-11 items-center gap-2.5">
                    <input
                      type="radio"
                      name="when"
                      checked={values.when === w}
                      onChange={() => set("when", w)}
                      className="size-4 accent-lime"
                    />
                    {w === "now" ? "Send now" : "Schedule for later"}
                  </label>
                ))}
              </div>
              {values.when === "later" && (
                <Field id="campaign-send-at" error={errors.send_at}>
                  <TextField
                    id="campaign-send-at"
                    label="Send on"
                    type="datetime-local"
                    value={values.send_at}
                    onChange={(e) => set("send_at", e.target.value)}
                    {...describedBy("campaign-send-at", errors.send_at)}
                  />
                </Field>
              )}
            </fieldset>

            {problem && <ProblemNotice problem={problem} />}

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5">
              <span className="text-[15px]" aria-live="polite">
                Goes to <strong className="font-mono text-lime">{reach ? people : "…"}</strong>{" "}
                {people === 1 ? "person" : "people"}
              </span>
              <Button type="submit" size="lg" disabled={pending}>
                {pending ? "Sending…" : values.when === "later" ? "Schedule" : "Send now"}
              </Button>
            </div>
          </form>
        </Card>

        <aside
          aria-label="Phone preview"
          className="flex min-w-0 flex-[1_1_300px] flex-col items-center gap-3"
        >
          <Eyebrow>Preview · on a phone</Eyebrow>
          <div className="box-border flex h-[520px] w-[300px] max-w-full flex-col gap-3 rounded-[40px] border-[10px] border-surface-raised bg-[radial-gradient(120%_80%_at_50%_0%,#2B2F24,#0B0C0A)] px-3.5 py-11">
            <div className="flex flex-col gap-1.5 rounded-[18px] bg-[rgba(242,244,236,.94)] p-3.5 text-on-lime">
              <span className="text-xs text-[#4A4F3E]">{gymName} · now</span>
              <strong className="text-sm">{values.title || "Your title"}</strong>
              <span className="text-[13px] leading-snug text-[#2B2F24]">
                {values.body || "Your message shows here."}
              </span>
            </div>
            {values.sms && (
              <div className="flex flex-col gap-1.5 rounded-[18px] bg-[rgba(242,244,236,.94)] p-3.5 text-on-lime">
                <span className="text-xs text-[#4A4F3E]">SMS</span>
                <span className="text-[13px] leading-snug text-[#2B2F24]">{smsText}</span>
              </div>
            )}
          </div>
        </aside>
      </div>
    </>
  );
}
