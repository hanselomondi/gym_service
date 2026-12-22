import { Suspense } from "react";

import { MemberShell } from "@/components/app/member-shell";
import { Skeleton } from "@/components/app/skeleton";
import { api } from "@/lib/api";
import { displayName, requireGymRole } from "@/lib/session";

export default function MemberLayout({ children, params }: LayoutProps<"/g/[slug]/me">) {
  return (
    <Suspense
      fallback={
        <div className="p-9">
          <Skeleton />
        </div>
      }
    >
      <MemberFrame params={params}>{children}</MemberFrame>
    </Suspense>
  );
}

async function MemberFrame({
  params,
  children,
}: {
  params: LayoutProps<"/g/[slug]/me">["params"];
  children: React.ReactNode;
}) {
  const { slug } = await params;
  const { me, gym } = await requireGymRole(slug, ["client"]);
  // The count on "Inbox". Not worth failing the whole area over.
  const unread = await (await api(slug)).GET("/api/v1/my/notifications/unread/");
  return (
    <MemberShell
      gymName={gym?.gym_name ?? slug}
      personName={displayName(me)}
      unread={unread.data?.unread ?? 0}
    >
      {children}
    </MemberShell>
  );
}
