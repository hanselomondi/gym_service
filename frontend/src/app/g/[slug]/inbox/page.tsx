import { notFound, redirect } from "next/navigation";
import { Suspense } from "react";

import { signInUrl } from "@/lib/hosts";
import { getMe } from "@/lib/session";

/** Where push notifications point by default: each person's own inbox, by role. */
export default function InboxRedirect({ params }: PageProps<"/g/[slug]/inbox">) {
  return (
    <Suspense fallback={null}>
      <ToInbox params={params} />
    </Suspense>
  );
}

const INBOX: Record<string, string> = {
  client: "/me/inbox",
  instructor: "/staff/inbox",
  staff: "/staff/inbox",
  admin: "/admin/notifications",
};

async function ToInbox({
  params,
}: {
  params: PageProps<"/g/[slug]/inbox">["params"];
}): Promise<React.ReactNode> {
  const { slug } = await params;
  const me = await getMe();
  if (!me) redirect(signInUrl(slug, "/inbox"));
  const gym = me.gyms.find((g) => g.gym_slug === slug && g.state === "active");
  if (gym) redirect(INBOX[gym.role] ?? "/enter");
  notFound();
}
