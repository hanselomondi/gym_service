"use client";

import { type FormEvent, type ReactNode, useState, useTransition } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/cn";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { SelectField, TextField } from "@/components/ui/field";
import { describedBy, Field, FormDialog } from "@/components/ui/form-dialog";
import { ProblemNotice } from "@/components/ui/problem-notice";
import type { ScheduleItem } from "@/lib/api";
import type { Problem } from "@/lib/problem";
import { gymDay, gymTime } from "@/lib/schedule";
import { formatLongDay } from "@/lib/subscriptions";
import { gymDateTime } from "@/lib/visits";

import { addItem, changeItem } from "./actions";

export type Option = { id: string; name: string };
export type ClassTypeOption = Option & { minutes: number };
export type PersonOption = Option & { role: string };

type Kind = "class" | "shift";
type Scope = "this" | "following";

type Values = {
  kind: Kind;
  class_type: string;
  title: string;
  person: string;
  day: string;
  time: string;
  minutes: string;
  weekly: boolean;
  scope: Scope;
};
type Errors = Partial<Record<keyof Values | "starts_at", string>>;

/** Who can be booked for each kind; the API checks this too. */
const ROLES: Record<Kind, string[]> = {
  class: ["instructor", "admin"],
  shift: ["staff", "instructor", "admin"],
};

function valuesFrom(item: ScheduleItem | null, day: string): Values {
  return {
    kind: (item?.kind as Kind) ?? "class",
    class_type: item?.class_type ?? "",
    title: item?.title ?? "",
    person: item?.person.id ?? "",
    day: item ? gymDay(item.starts_at) : day,
    time: item ? gymTime(item.starts_at) : "06:00",
    minutes: item ? String(item.minutes) : "",
    weekly: false,
    scope: "this",
  };
}

function check(values: Values): Errors {
  const errors: Errors = {};
  if (values.kind === "class" && !values.class_type) errors.class_type = "Choose a class type.";
  if (values.kind === "shift" && !values.title.trim())
    errors.title = "Give the shift a name, e.g. Floor shift.";
  if (!values.person) errors.person = "Choose who it's for.";
  if (!values.day) errors.day = "Choose a day.";
  if (!/^\d{2}:\d{2}$/.test(values.time)) errors.time = "Choose a start time.";
  const minutes = Number(values.minutes);
  if (!/^\d+$/.test(values.minutes) || minutes < 5 || minutes > 1440)
    errors.minutes = "Minutes, from 5 to 1440.";
  return errors;
}

/** Pill-shaped radio buttons. */
function Choice<T extends string>({
  legend,
  name,
  value,
  options,
  onChange,
}: {
  legend: string;
  name: string;
  value: T;
  options: Array<[T, string]>;
  onChange: (value: T) => void;
}) {
  return (
    <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
      <legend className="mb-2 text-[13px] font-semibold text-ink-soft">{legend}</legend>
      <div className="flex flex-wrap gap-2.5">
        {options.map(([option, label]) => (
          <label
            key={option}
            className={cn(
              "inline-flex min-h-11 cursor-pointer items-center gap-2.5 rounded-full border-[1.5px] px-4.5 text-sm font-semibold has-focus-visible:outline-2 has-focus-visible:outline-lime",
              value === option
                ? "border-lime bg-lime-deep text-lime"
                : "border-line-strong text-ink-soft hover:border-lime",
            )}
          >
            <input
              type="radio"
              name={name}
              value={option}
              checked={value === option}
              onChange={() => onChange(option)}
              className="accent-lime"
            />
            {label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/**
 * Add a class or shift, or change one. Changing a weekly one asks whether it's just this
 * one or this and every week after; the second asks to confirm, as it changes many.
 */
export function ItemDialog({
  slug,
  item,
  day,
  classTypes,
  people,
  trigger,
  open: controlledOpen,
  onOpenChange,
}: {
  slug: string;
  item: ScheduleItem | null;
  /** Default day for a new one. */
  day: string;
  classTypes: ClassTypeOption[];
  people: PersonOption[];
  trigger?: ReactNode;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
}) {
  const confirm = useConfirm();
  const [ownOpen, setOwnOpen] = useState(false);
  const open = controlledOpen ?? ownOpen;
  const setOpen = onOpenChange ?? setOwnOpen;
  const [values, setValues] = useState<Values>(() => valuesFrom(item, day));
  const [errors, setErrors] = useState<Errors>({});
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();
  const bookable = people.filter((p) => ROLES[values.kind].includes(p.role));
  // A class type retired since this class was added still shows, so the form stays valid.
  const types =
    item?.class_type && !classTypes.some((t) => t.id === item.class_type)
      ? [...classTypes, { id: item.class_type, name: item.name, minutes: item.minutes }]
      : classTypes;

  function set<K extends keyof Values>(key: K, value: Values[K]) {
    setValues((v) => ({ ...v, [key]: value }));
    setErrors((e) => ({ ...e, [key]: undefined }));
  }

  function chooseClassType(id: string) {
    const type = classTypes.find((t) => t.id === id);
    setValues((v) => ({ ...v, class_type: id, minutes: type ? String(type.minutes) : v.minutes }));
    setErrors((e) => ({ ...e, class_type: undefined, minutes: undefined }));
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const found = check(values);
    setErrors(found);
    setProblem(null);
    if (Object.keys(found).length) return;

    const starts_at = gymDateTime(values.day, values.time);
    const minutes = Number(values.minutes);
    const what =
      values.kind === "class"
        ? { class_type: values.class_type }
        : { title: values.title.trim(), class_type: null };

    if (item && values.scope === "following") {
      const weekday = formatLongDay(gymDay(item.starts_at)).split(" ")[0];
      const ok = await confirm({
        title: `Change every ${weekday} from ${formatLongDay(gymDay(item.starts_at))}?`,
        body: `${item.name} changes from this one on, every week. Earlier weeks stay as they were, and any of the later ones you changed or cancelled one at a time are replaced.`,
        confirmLabel: "Change every week",
      });
      if (!ok) return;
    }

    startTransition(async () => {
      const result = item
        ? await changeItem(slug, item.id, {
            scope: values.scope,
            person: values.person,
            starts_at,
            minutes,
            ...what,
          })
        : await addItem(slug, {
            kind: values.kind,
            person: values.person,
            starts_at,
            minutes,
            weekly: values.weekly,
            ...what,
          });
      if (!result.ok) {
        const fields: Errors = {};
        for (const [field, messages] of Object.entries(result.problem.errors ?? {}))
          fields[field as keyof Errors] = messages[0];
        setErrors(fields);
        if (!Object.keys(fields).length) setProblem(result.problem);
        return;
      }
      setOpen(false);
    });
  }

  const isClass = values.kind === "class";
  return (
    <FormDialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) {
          setValues(valuesFrom(item, day));
          setErrors({});
          setProblem(null);
        }
      }}
      trigger={trigger}
      title={item ? `Change ${item.name}` : "Add a class or shift"}
      description={
        item
          ? "Nobody can have two classes, or two shifts, at the same time. A class during the same person's shift is fine."
          : "Once, or every week. Nobody can have two classes, or two shifts, at the same time."
      }
      submitLabel={item ? "Save changes" : "Add to schedule"}
      pending={pending}
      onSubmit={submit}
    >
      {!item && (
        <Choice
          legend="What"
          name="item-kind"
          value={values.kind}
          options={[
            ["class", "Class"],
            ["shift", "Shift"],
          ]}
          onChange={(kind) => {
            setValues((v) => ({ ...v, kind, person: "" }));
            setErrors({});
          }}
        />
      )}
      {isClass ? (
        <Field id="item-class-type" error={errors.class_type}>
          <SelectField
            id="item-class-type"
            label="Class type"
            value={values.class_type}
            onChange={(e) => chooseClassType(e.target.value)}
            {...describedBy("item-class-type", errors.class_type)}
          >
            <option value="">Choose a class type…</option>
            {types.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </SelectField>
        </Field>
      ) : (
        <Field id="item-title" error={errors.title}>
          <TextField
            id="item-title"
            label="Shift"
            placeholder="e.g. Front desk, Floor shift"
            value={values.title}
            onChange={(e) => set("title", e.target.value)}
            {...describedBy("item-title", errors.title)}
          />
        </Field>
      )}
      <Field id="item-person" error={errors.person}>
        <SelectField
          id="item-person"
          label={isClass ? "Coach" : "Who"}
          value={values.person}
          onChange={(e) => set("person", e.target.value)}
          {...describedBy("item-person", errors.person)}
        >
          <option value="">Choose…</option>
          {bookable.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </SelectField>
      </Field>
      <div className="grid grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_minmax(0,1fr)] gap-4 max-sm:grid-cols-2 [&_input]:w-full [&_input]:min-w-0">
        <Field id="item-day" error={errors.day}>
          <TextField
            id="item-day"
            label="Day"
            type="date"
            value={values.day}
            onChange={(e) => set("day", e.target.value)}
            {...describedBy("item-day", errors.day)}
          />
        </Field>
        <Field id="item-time" error={errors.time ?? errors.starts_at}>
          <TextField
            id="item-time"
            label="Starts"
            type="time"
            value={values.time}
            onChange={(e) => set("time", e.target.value)}
            {...describedBy("item-time", errors.time ?? errors.starts_at)}
          />
        </Field>
        <Field id="item-minutes" error={errors.minutes}>
          <TextField
            id="item-minutes"
            label="Minutes"
            inputMode="numeric"
            value={values.minutes}
            onChange={(e) => set("minutes", e.target.value.replace(/[^\d]/g, ""))}
            {...describedBy("item-minutes", errors.minutes)}
          />
        </Field>
      </div>
      {!item && (
        <label className="flex items-start gap-3 text-sm text-ink-soft">
          <input
            type="checkbox"
            checked={values.weekly}
            onChange={(e) => set("weekly", e.target.checked)}
            className="mt-0.5 size-4 accent-lime"
          />
          <span>
            <span className="font-semibold text-ink">Repeat every week</span> on this day and time,
            12 weeks ahead and kept topped up.
          </span>
        </label>
      )}
      {item?.weekly && (
        <Choice
          legend="Change"
          name="item-scope"
          value={values.scope}
          options={[
            ["this", "Just this one"],
            ["following", "This one and every week after"],
          ]}
          onChange={(scope) => set("scope", scope)}
        />
      )}
      {problem && <ProblemNotice problem={problem} />}
    </FormDialog>
  );
}

/** The "+ Add class or shift" button with its dialog. */
export function AddItemButton(
  props: Omit<Parameters<typeof ItemDialog>[0], "item" | "trigger" | "open" | "onOpenChange">,
) {
  return <ItemDialog {...props} item={null} trigger={<Button>+ Add class or shift</Button>} />;
}
