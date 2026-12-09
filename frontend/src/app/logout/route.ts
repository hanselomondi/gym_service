import { type NextRequest, NextResponse } from "next/server";

import { auth, signOut } from "@/auth";
import { safePath } from "@/lib/safe-path";
import { siteOrigin } from "@/lib/site-origin";

/**
 * POST /logout (form field `next`, e.g. "/g/ironworks")
 *
 * Ends both sessions: the app's cookie, and the Keycloak session. Without the second, the
 * next "Member login" would sign the same person straight back in without a password,
 * which matters on a shared front-desk computer.
 */
export async function POST(request: NextRequest) {
  const origin = siteOrigin(request);
  const form = await request.formData();
  const next = safePath(String(form.get("next") ?? "/"), origin);
  const session = await auth();

  await signOut({ redirect: false });

  const issuer = process.env.AUTH_KEYCLOAK_ISSUER;
  if (!issuer || !session?.idToken) {
    return NextResponse.redirect(new URL(next, origin), 303);
  }
  const logout = new URL(`${issuer}/protocol/openid-connect/logout`);
  logout.searchParams.set("id_token_hint", session.idToken);
  logout.searchParams.set("post_logout_redirect_uri", new URL(next, origin).toString());
  return NextResponse.redirect(logout, 303);
}
