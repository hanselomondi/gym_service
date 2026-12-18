"use client";

import { type FormEvent, useState, useTransition } from "react";

import { Button } from "@/components/ui/button";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { SelectField, TextField } from "@/components/ui/field";
import { describedBy, Field, FormDialog } from "@/components/ui/form-dialog";
import { ProblemNotice } from "@/components/ui/problem-notice";
import type { Plan } from "@/lib/api";
import type { Problem } from "@/lib/problem";

import { retirePlan, runPlanTransition } from "./actions";
import { PlanDialog } from "./plan-dialog";

/**
 * A plan card's buttons: Edit, and the state changes the API allows
 * (`available_transitions`): Retire (with a replacement when people are on it) or Reinstate.
 */
export function PlanActions({
  slug,
  plan,
  activePlans,
  graduationOptions,
}: {
  slug: string;
  plan: Plan;
  activePlans: Array<Pick<Plan, "id" | "name">>;
  graduationOptions: Array<Pick<Plan, "id" | "name">>;
}) {
  const confirm = useConfirm();
  const [pending, startTransition] = useTransition();
  const [problem, setProblem] = useState<Problem | null>(null);
  const transitions = plan.available_transitions;
  // "retire" is offered only when it can run now; a plan in use also needs a replacement,
  // which the retire dialog asks for. So the button shows whenever the plan is active.
  const canRetire = plan.state === "active";

  async function reinstate() {
    const ok = await confirm({
      title: `Offer ${plan.name} again?`,
      body: "New members can be put on it, and it shows on the public site if it's public. People who were due to move off it at renewal stay on it.",
      confirmLabel: "Reinstate",
    });
    if (!ok) return;
    setProblem(null);
    startTransition(async () => {
      const result = await runPlanTransition(slug, plan.id, "reinstate");
      if (!result.ok) setProblem(result.problem);
    });
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2.5">
        {plan.state === "active" && (
          <PlanDialog
            slug={slug}
            plan={plan}
            graduationOptions={graduationOptions}
            trigger={<Button variant="ghost">Edit</Button>}
          />
        )}
        {canRetire && (
          <RetireDialog
            slug={slug}
            plan={plan}
            replacements={activePlans.filter((p) => p.id !== plan.id)}
          />
        )}
        {transitions.includes("reinstate") && (
          <Button variant="ghost" disabled={pending} onClick={reinstate}>
            Reinstate
          </Button>
        )}
      </div>
      {problem && <ProblemNotice problem={problem} />}
    </div>
  );
}

function RetireDialog({
  slug,
  plan,
  replacements,
}: {
  slug: string;
  plan: Plan;
  replacements: Array<Pick<Plan, "id" | "name">>;
}) {
  const confirm = useConfirm();
  const [open, setOpen] = useState(false);
  const [replacement, setReplacement] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | undefined>();
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();
  const inUse = plan.subscriber_count > 0;
  const people = `${plan.subscriber_count} ${plan.subscriber_count === 1 ? "person" : "people"}`;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setProblem(null);
    if (inUse && !replacement) {
      setError("Choose where these people move at their next renewal.");
      return;
    }
    const target = replacements.find((p) => p.id === replacement);
    const ok = await confirm({
      title: `Retire ${plan.name}?`,
      body: inUse
        ? `Nobody new can join it and it leaves the public site. The ${people} on it keep their current period, then move to ${target?.name} at their next renewal.`
        : "Nobody new can join it and it leaves the public site. You can reinstate it later.",
      confirmLabel: "Retire plan",
      danger: true,
    });
    if (!ok) return;
    startTransition(async () => {
      const result = await retirePlan(slug, plan.id, replacement || null, reason.trim());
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
          setReplacement("");
          setReason("");
          setError(undefined);
          setProblem(null);
        }
      }}
      trigger={<Button variant="ghost">Retire</Button>}
      title={`Retire ${plan.name}`}
      description={
        inUse
          ? `${people} ${plan.subscriber_count === 1 ? "is" : "are"} on this plan. They keep what they've paid for, then move to the plan you choose at their next renewal.`
          : "Nobody is on this plan."
      }
      submitLabel="Continue"
      pending={pending}
      onSubmit={submit}
    >
      {inUse && (
        <Field id="retire-replacement" error={error}>
          <SelectField
            id="retire-replacement"
            label="Move them to"
            value={replacement}
            onChange={(e) => {
              setReplacement(e.target.value);
              setError(undefined);
            }}
            {...describedBy("retire-replacement", error)}
          >
            <option value="">Choose a plan…</option>
            {replacements.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </SelectField>
        </Field>
      )}
      <TextField
        id="retire-reason"
        label="Reason (optional, kept in the log)"
        value={reason}
        onChange={(e) => setReason(e.target.value)}
      />
      {problem && <ProblemNotice problem={problem} />}
    </FormDialog>
  );
}
