import { notFound, redirect } from "next/navigation";
import { Suspense } from "react";

import { areaFor, getMe } from "@/lib/session";

/**
 * /g/<slug>/enter: "Member login" on the public site. The proxy sends signed-out visitors to
 * Keycloak first; once signed in, each person lands in their own area of this gym by role.
 */
export default function EnterPage({ params }: PageProps<"/g/[slug]/enter">) {
  return (
    <Suspense fallback={null}>
      <Enter params={params} />
    </Suspense>
  );
}

async function Enter({
  params,
}: {
  params: PageProps<"/g/[slug]/enter">["params"];
}): Promise<React.ReactNode> {
  const { slug } = await params;
  const me = await getMe();
  if (!me) redirect(`/login?callbackUrl=${encodeURIComponent(`/g/${slug}/enter`)}`);
  const gym = me.gyms.find((g) => g.gym_slug === slug && g.state === "active");
  if (gym) redirect(areaFor(slug, gym.role));
  if (me.is_platform_admin) redirect(areaFor(slug, "admin"));
  notFound();
}
