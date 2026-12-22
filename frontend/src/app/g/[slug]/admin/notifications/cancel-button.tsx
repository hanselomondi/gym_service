"use client";

import { useState, useTransition } from "react";

import { Button } from "@/components/ui/button";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { ProblemNotice } from "@/components/ui/problem-notice";
import type { Problem } from "@/lib/problem";

import { cancelCampaign } from "./actions";

export function CancelCampaignButton({
  slug,
  id,
  title,
}: {
  slug: string;
  id: string;
  title: string;
}) {
  const confirm = useConfirm();
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();

  async function cancel() {
    const ok = await confirm({
      title: `Cancel "${title}"?`,
      body: "It won't be sent. To send it later, write it again.",
      confirmLabel: "Cancel message",
      cancelLabel: "Keep it",
      danger: true,
    });
    if (!ok) return;
    startTransition(async () => {
      const result = await cancelCampaign(slug, id);
      setProblem(result.ok ? null : result.problem);
    });
  }

  return (
    <div className="flex flex-col items-end gap-2">
      <Button variant="ghost" onClick={cancel} disabled={pending}>
        {pending ? "Cancelling…" : "Cancel"}
      </Button>
      {problem && <ProblemNotice problem={problem} />}
    </div>
  );
}
