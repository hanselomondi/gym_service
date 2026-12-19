import { Suspense } from "react";

import { AdminShell } from "@/components/app/admin-shell";
import { Skeleton } from "@/components/app/skeleton";
import { api } from "@/lib/api";
import { displayName, requireGymRole } from "@/lib/session";

export default function AdminLayout({ children, params }: LayoutProps<"/g/[slug]/admin">) {
  return (
    <Suspense
      fallback={
        <div className="p-9">
          <Skeleton />
        </div>
      }
    >
      <AdminFrame params={params}>{children}</AdminFrame>
    </Suspense>
  );
}

async function AdminFrame({
  params,
  children,
}: {
  params: LayoutProps<"/g/[slug]/admin">["params"];
  children: React.ReactNode;
}) {
  const { slug } = await params;
  const { me, gym } = await requireGymRole(slug, ["admin"]);
  // The count on "Visit requests". Not worth failing the whole area over.
  const visits = await (await api(slug)).GET("/api/v1/visit-requests/summary/");
  return (
    <AdminShell
      gymName={gym?.gym_name ?? slug}
      personName={displayName(me)}
      roleLabel={me.is_platform_admin && !gym ? "Platform admin" : "Gym admin"}
      visitsWaiting={visits.data?.new ?? 0}
    >
      {children}
    </AdminShell>
  );
}
