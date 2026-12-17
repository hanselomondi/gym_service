"use client";

import { useState, useTransition } from "react";

import { Button } from "@/components/ui/button";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { KeyValue } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { StatusPill } from "@/components/ui/status-pill";
import type { InvitationSummary } from "@/lib/api";
import { type Channel, CHANNEL_LABEL, deliveryLine, formatWhen } from "@/lib/onboarding";
import type { Problem } from "@/lib/problem";

import { resendInvitation } from "./actions";

/**
 * For someone who hasn't set their password yet: where their link went, whether it still
 * works, and a way to send a new one (by either channel they have a contact for).
 */
export function InvitationPanel({
  slug,
  membershipId,
  firstName,
  phone,
  email,
  invitation,
}: {
  slug: string;
  membershipId: string;
  firstName: string;
  phone: string;
  email: string;
  invitation: InvitationSummary | null;
}) {
  const confirm = useConfirm();
  const [pending, startTransition] = useTransition();
  const [problem, setProblem] = useState<Problem | null>(null);
  const [sent, setSent] = useState(false);

  const contacts: Array<[Channel, string]> = [];
  if (phone) contacts.push(["sms", phone]);
  if (email) contacts.push(["email", email]);
  // The channel used last goes first.
  contacts.sort(([a]) => (a === invitation?.channel ? -1 : 1));

  async function send(channel: Channel, to: string) {
    const ok = await confirm({
      title: `Send ${firstName} a new link?`,
      body: (
        <>
          {invitation ? "The link sent earlier stops working. " : ""}
          The new one goes by {CHANNEL_LABEL[channel]} to{" "}
          <span className="font-mono text-ink">{to}</span> and works for 48 hours.
        </>
      ),
      confirmLabel: "Send new link",
    });
    if (!ok) return;
    setProblem(null);
    setSent(false);
    startTransition(async () => {
      const result = await resendInvitation(slug, membershipId, channel);
      if (result.ok) setSent(true);
      else setProblem(result.problem);
    });
  }

  return (
    <section className="flex flex-col gap-3 border-t border-line pt-4">
      <span className="eyebrow">Set-password link</span>
      {invitation ? (
        <KeyValue
          items={[
            ["Sent", `${deliveryLine(invitation.channel, invitation.recipient)}`],
            ["On", formatWhen(invitation.sent_at)],
            [
              "Status",
              invitation.state === "expired" ? (
                <StatusPill
                  state="expired"
                  label={`Expired ${formatWhen(invitation.expires_at)}`}
                />
              ) : (
                <span>Works until {formatWhen(invitation.expires_at)}</span>
              ),
            ],
          ]}
        />
      ) : (
        <p className="m-0 text-sm text-muted">No link has been sent yet.</p>
      )}
      <div className="flex flex-wrap gap-2.5">
        {contacts.map(([channel, to], index) => (
          <Button
            key={channel}
            variant={index === 0 && invitation?.state === "expired" ? "primary" : "ghost"}
            disabled={pending}
            onClick={() => send(channel, to)}
          >
            {index === 0 && invitation ? "Resend link" : `Send by ${CHANNEL_LABEL[channel]}`}
          </Button>
        ))}
      </div>
      <p role="status" className="m-0 text-sm text-lime empty:hidden">
        {sent ? `New link sent to ${firstName}.` : ""}
      </p>
      {problem && <ProblemNotice problem={problem} />}
    </section>
  );
}
