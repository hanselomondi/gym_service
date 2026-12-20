"use client";

import { type FormEvent, type ReactNode, useState, useTransition } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/cn";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { TextField } from "@/components/ui/field";
import { describedBy, Field, FormDialog } from "@/components/ui/form-dialog";
import { EmptyState } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { StatusPill } from "@/components/ui/status-pill";
import type { ClassType } from "@/lib/api";
import { fieldErrorsFrom } from "@/lib/onboarding";
import type { Problem } from "@/lib/problem";
import { lengthLabel } from "@/lib/schedule";

import { runClassTypeTransition, saveClassType } from "./actions";

type Values = { name: string; description: string; minutes: string };
type Errors = Partial<Record<keyof Values, string>>;

function ClassTypeDialog({
  slug,
  classType,
  trigger,
}: {
  slug: string;
  classType: ClassType | null;
  trigger: ReactNode;
}) {
  const initial = (): Values => ({
    name: classType?.name ?? "",
    description: classType?.description ?? "",
    minutes: String(classType?.minutes ?? 60),
  });
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<Values>(initial);
  const [errors, setErrors] = useState<Errors>({});
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();

  function set(key: keyof Values, value: string) {
    setValues((v) => ({ ...v, [key]: value }));
    setErrors((e) => ({ ...e, [key]: undefined }));
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const found: Errors = {};
    if (!values.name.trim()) found.name = "Give the class a name, e.g. HIIT.";
    const minutes = Number(values.minutes);
    if (!/^\d+$/.test(values.minutes) || minutes < 5 || minutes > 600)
      found.minutes = "Minutes, from 5 to 600.";
    setErrors(found);
    setProblem(null);
    if (Object.keys(found).length) return;
    startTransition(async () => {
      const result = await saveClassType(slug, classType?.id ?? null, {
        name: values.name.trim(),
        description: values.description.trim(),
        minutes,
      });
      if (!result.ok) {
        const fields = fieldErrorsFrom(result.problem.errors) as Errors;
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
          setValues(initial());
          setErrors({});
          setProblem(null);
        }
      }}
      trigger={trigger}
      title={classType ? `Edit ${classType.name}` : "New class type"}
      description={
        classType
          ? "A new name shows on every class of this type, past and future."
          : "A kind of class you run. It's listed on your public site under Programs."
      }
      submitLabel={classType ? "Save changes" : "Add class type"}
      pending={pending}
      onSubmit={submit}
    >
      <Field id="class-type-name" error={errors.name}>
        <TextField
          id="class-type-name"
          label="Name"
          placeholder="e.g. Strength, HIIT"
          value={values.name}
          onChange={(e) => set("name", e.target.value)}
          {...describedBy("class-type-name", errors.name)}
        />
      </Field>
      <Field id="class-type-description" error={errors.description}>
        <TextField
          id="class-type-description"
          label="Description (optional, shown publicly)"
          value={values.description}
          onChange={(e) => set("description", e.target.value)}
          {...describedBy("class-type-description", errors.description)}
        />
      </Field>
      <Field id="class-type-minutes" error={errors.minutes}>
        <TextField
          id="class-type-minutes"
          label="Usual length (minutes)"
          inputMode="numeric"
          value={values.minutes}
          onChange={(e) => set("minutes", e.target.value.replace(/[^\d]/g, ""))}
          {...describedBy("class-type-minutes", errors.minutes)}
        />
      </Field>
      {problem && <ProblemNotice problem={problem} />}
    </FormDialog>
  );
}

function ClassTypeRow({ slug, classType }: { slug: string; classType: ClassType }) {
  const confirm = useConfirm();
  const [pending, startTransition] = useTransition();
  const [problem, setProblem] = useState<Problem | null>(null);
  const retired = classType.state !== "active";

  async function change(transition: "retire" | "reinstate") {
    const ok = await confirm(
      transition === "retire"
        ? {
            title: `Retire ${classType.name}?`,
            body: "No new classes of this type can be added, and it leaves the public site's Programs. Classes already on the schedule stay. You can reinstate it.",
            confirmLabel: "Retire",
            danger: true,
          }
        : {
            title: `Reinstate ${classType.name}?`,
            body: "It can be scheduled again and shows on the public site's Programs.",
            confirmLabel: "Reinstate",
          },
    );
    if (!ok) return;
    setProblem(null);
    startTransition(async () => {
      const result = await runClassTypeTransition(slug, classType.id, transition);
      if (!result.ok) setProblem(result.problem);
    });
  }

  return (
    <li
      aria-label={classType.name}
      className={cn("flex flex-col gap-3 border-b border-line py-4", retired && "opacity-75")}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-1">
          <span className="font-semibold">
            {classType.name}{" "}
            <span className="font-normal text-muted">· {lengthLabel(classType.minutes ?? 60)}</span>
          </span>
          {classType.description && (
            <span className="text-sm text-ink-soft">{classType.description}</span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          {retired && <StatusPill state={classType.state} />}
          {!retired && (
            <ClassTypeDialog
              slug={slug}
              classType={classType}
              trigger={<Button variant="quiet">Edit</Button>}
            />
          )}
          {classType.available_transitions.includes("retire") && (
            <Button variant="quiet" disabled={pending} onClick={() => change("retire")}>
              Retire
            </Button>
          )}
          {classType.available_transitions.includes("reinstate") && (
            <Button variant="quiet" disabled={pending} onClick={() => change("reinstate")}>
              Reinstate
            </Button>
          )}
        </div>
      </div>
      {problem && <ProblemNotice problem={problem} />}
    </li>
  );
}

/** The gym's class types: add, edit, retire and reinstate. Active ones first. */
export function ClassTypes({ slug, classTypes }: { slug: string; classTypes: ClassType[] }) {
  const sorted = [...classTypes].sort(
    (a, b) => Number(a.state !== "active") - Number(b.state !== "active"),
  );
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="m-0 display text-[22px]">Class types</h2>
        <ClassTypeDialog
          slug={slug}
          classType={null}
          trigger={<Button variant="ghost">New class type</Button>}
        />
      </div>
      {sorted.length === 0 ? (
        <EmptyState title="No class types yet">
          Add the kinds of class you run, such as Strength or HIIT. Then add them to the week.
        </EmptyState>
      ) : (
        <ul className="m-0 list-none p-0">
          {sorted.map((classType) => (
            <ClassTypeRow key={classType.id} slug={slug} classType={classType} />
          ))}
        </ul>
      )}
    </div>
  );
}
