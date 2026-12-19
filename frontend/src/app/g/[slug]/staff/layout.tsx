import { Suspense } from "react";

import { Skeleton } from "@/components/app/skeleton";
import { StaffShell } from "@/components/app/staff-shell";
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
  return (
    <StaffShell
      slug={slug}
      gymName={gym?.gym_name ?? slug}
      personName={displayName(me)}
      roleLabel={role === "instructor" ? "Instructor" : "Staff"}
      frontDesk={role === "staff"}
    >
      {children}
    </StaffShell>
  );
}
