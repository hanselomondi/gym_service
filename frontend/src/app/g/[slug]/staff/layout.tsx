import { Suspense } from "react";

import { Skeleton } from "@/components/app/skeleton";
import { StaffShell } from "@/components/app/staff-shell";
import { api } from "@/lib/api";
import { displayName, requireGymRole } from "@/lib/session";

export default function StaffLayout({ children, params }: LayoutProps<"/g/[slug]/staff">) {
  return (
    <Suspense
      fallback={
        <div className="p-9">
          <Skeleton />
        </div>
      }
    >
      <StaffFrame params={params}>{children}</StaffFrame>
    </Suspense>
  );
}

async function StaffFrame({
  params,
  children,
}: {
  params: LayoutProps<"/g/[slug]/staff">["params"];
  children: React.ReactNode;
}) {
  const { slug } = await params;
  const { me, gym, role } = await requireGymRole(slug, ["instructor", "staff"]);
  // The count on "Inbox". Not worth failing the whole area over.
  const unread = await (await api(slug)).GET("/api/v1/my/notifications/unread/");
  return (
    <StaffShell
      gymName={gym?.gym_name ?? slug}
      personName={displayName(me)}
      roleLabel={role === "instructor" ? "Instructor" : "Staff"}
      frontDesk={role === "staff"}
      unread={unread.data?.unread ?? 0}
    >
      {children}
    </StaffShell>
  );
}
