"use client";

import { useState, useTransition } from "react";

import { Button } from "@/components/ui/button";
import { useConfirm, type ConfirmOptions } from "@/components/ui/confirm-dialog";
import { ProblemNotice } from "@/components/ui/problem-notice";
import type { Problem } from "@/lib/problem";

import { runMembershipTransition } from "./actions";

type Copy = { label: string } & Omit<ConfirmOptions, "confirmLabel"> & { confirmLabel?: string };

/** What each membership transition says before it runs. Unknown names get a generic prompt. */
function copyFor(transition: string, name: string, gymName: string): Copy {
  const first = name.split(" ")[0] || name;
  switch (transition) {
    case "deactivate":
      return {
        label: "Deactivate",
        title: `Deactivate ${name}?`,
        body: `${first} will no longer be able to use ${gymName} in the app. You can reactivate them later.`,
        danger: true,
      };
    case "reactivate":
      return {
        label: "Reactivate",
        title: `Reactivate ${name}?`,
        body: `${first} can use ${gymName} in the app again, with the same role as before.`,
      };
    case "activate":
      return {
        label: "Activate account",
        title: `Activate ${name}'s account?`,
        body: `People normally activate themselves from the link we send. Activate now only if you have confirmed it's ${first}.`,
      };
    default:
      return {
        label: transition.replace(/_/g, " "),
        title: `${transition.replace(/_/g, " ")}?`,
        body: "This changes their status in this gym.",
      };
  }
}

/**
 * Buttons for the transitions the API says this admin may run right now
 * (`available_transitions`), so the rules live in one place: the backend.
 * Each one asks for confirmation first.
 */
export function TransitionButtons({
  slug,
  gymName,
  membershipId,
  personName,
  available,
}: {
  slug: string;
  gymName: string;
  membershipId: string;
  personName: string;
  available: string[];
}) {
  const confirm = useConfirm();
  const [pending, startTransition] = useTransition();
  const [problem, setProblem] = useState<Problem | null>(null);

  if (available.length === 0) {
    return <p className="m-0 text-sm text-muted">No changes available for this person.</p>;
  }

  async function run(name: string) {
    const copy = copyFor(name, personName, gymName);
    const ok = await confirm({ ...copy, confirmLabel: copy.confirmLabel ?? copy.label });
    if (!ok) return;
    setProblem(null);
    startTransition(async () => {
      const result = await runMembershipTransition(slug, membershipId, name);
      if (!result.ok) setProblem(result.problem);
    });
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2.5">
        {available.map((name) => {
          const copy = copyFor(name, personName, gymName);
          return (
            <Button
              key={name}
              variant={copy.danger ? "danger" : "ghost"}
              disabled={pending}
              onClick={() => run(name)}
            >
              {copy.label}
            </Button>
          );
        })}
      </div>
      {problem && <ProblemNotice problem={problem} />}
    </div>
  );
}
