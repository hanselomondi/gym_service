import type { ReactNode } from "react";

import { areaFor, getMe, type GymRole } from "@/lib/session";

/** What the way into each role's area is called on the public site. */
const AREA_LABEL: Record<GymRole, string> = {
  admin: "Admin dashboard",
  instructor: "My week",
  staff: "My week",
  client: "My membership",
};

/**
 * "Member login" on the public site, or, for someone signed in who belongs to this gym, a
 * link straight to their own area ("Admin dashboard", "My membership", "My week").
 * `render` draws either one, so the header button and the footer link share the logic.
 * Wrap it in <Suspense> with the signed-out version as the fallback.
 */
export async function AreaLink({
  slug,
  render,
}: {
  slug: string;
  render: (href: string, label: string, signedIn: boolean) => ReactNode;
}) {
  const me = await getMe();
  const gym = me?.gyms.find((g) => g.gym_slug === slug && g.state === "active");
  const role = (gym?.role ?? (me?.is_platform_admin ? "admin" : null)) as GymRole | null;
  if (!role) return render("/enter", "Member login", false);
  return render(areaFor(role), AREA_LABEL[role], true);
}
