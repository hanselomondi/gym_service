import type { NextRequest } from "next/server";

import { signIn } from "@/auth";
import { platformOrigin, safeUrl } from "@/lib/hosts";

/**
 * GET /login?callbackUrl=https://ironworks.dev.gymplatform.co.ke/admin (platform host only)
 * Goes straight to Keycloak's login page and comes back to callbackUrl, which may be on the
 * platform or on one of its gyms (see lib/hosts.ts). proxy.ts sends signed-out visitors here.
 */
export async function GET(request: NextRequest) {
  const origin = platformOrigin();
  const target = safeUrl(request.nextUrl.searchParams.get("callbackUrl"), origin);
  await signIn("keycloak", { redirectTo: target });
}
