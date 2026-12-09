import type { NextRequest } from "next/server";

import { signIn } from "@/auth";
import { safePath } from "@/lib/safe-path";
import { siteOrigin } from "@/lib/site-origin";

/**
 * GET /login?callbackUrl=/g/ironworks/admin
 * Goes straight to Keycloak's login page and comes back to callbackUrl (same site only).
 * Protected pages redirect here when the visitor is signed out (pages.signIn in auth.ts).
 */
export async function GET(request: NextRequest) {
  const target = safePath(request.nextUrl.searchParams.get("callbackUrl"), siteOrigin(request));
  await signIn("keycloak", { redirectTo: target });
}
