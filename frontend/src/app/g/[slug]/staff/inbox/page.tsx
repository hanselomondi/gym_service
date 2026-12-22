import type { Metadata } from "next";
import { Suspense } from "react";

import { Skeleton } from "@/components/app/skeleton";
import { Eyebrow, Heading } from "@/components/ui/primitives";

import { InboxView } from "../../inbox-view";

export const metadata: Metadata = { title: "Inbox" };

export default function InboxPage({ params, searchParams }: PageProps<"/g/[slug]/staff/inbox">) {
  return (
    <>
      <div className="flex flex-col gap-2.5">
        <Eyebrow>Notifications</Eyebrow>
        <Heading as="h1" size="page">
          Inbox
        </Heading>
      </div>
      <Suspense fallback={<Skeleton lines={6} />}>
        <Inbox params={params} searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Inbox({
  params,
  searchParams,
}: Pick<PageProps<"/g/[slug]/staff/inbox">, "params" | "searchParams">) {
  const [{ slug }, query] = await Promise.all([params, searchParams]);
  return <InboxView slug={slug} base="/staff/inbox" query={query} />;
}
