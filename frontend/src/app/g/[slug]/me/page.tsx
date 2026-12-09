import type { Metadata } from "next";
import { Suspense } from "react";

import { Skeleton } from "@/components/app/skeleton";
import { Card, EmptyState, Eyebrow, Heading } from "@/components/ui/primitives";
import { getMe } from "@/lib/session";

export const metadata: Metadata = { title: "My membership" };

/**
 * Member home. The membership card (days left, timeline, renew with M-Pesa) and payment
 * history arrive with frontend phase F1, when the memberships and payments APIs exist.
 */
export default function MemberHome() {
  return (
    <Suspense fallback={<Skeleton lines={2} />}>
      <Welcome />
    </Suspense>
  );
}

async function Welcome() {
  const me = await getMe();
  return (
    <>
      <div className="flex flex-col gap-2.5">
        <Eyebrow>Your gym</Eyebrow>
        <Heading as="h1" size="page">
          Welcome back,
          <br />
          <span className="text-lime">{me?.first_name || me?.username}</span>
        </Heading>
      </div>
      <Card className="p-8">
        <EmptyState title="Your membership will show here">
          Once the front desk records your plan, you&apos;ll see how many days you have left, when
          it ends, and a button to renew from your phone.
        </EmptyState>
      </Card>
    </>
  );
}
