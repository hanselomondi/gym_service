import { type NextRequest, NextResponse } from "next/server";

import { auth, signOut } from "@/auth";
import { platformUrl, requestOrigin, safeUrl } from "@/lib/hosts";

/**
 * POST /logout (form field `next`, e.g. "/"), on the platform or a gym's host.
 *
 * Ends both sessions: the app's cookie, and the Keycloak session. Without the second, the
 * next "Member login" would sign the same person straight back in without a password,
 * which matters on a shared front-desk computer.
 *
 * Keycloak only returns to addresses on the platform host, so it comes back through
 * /logout/done, which forwards to `next` (usually the gym's public site).
 */
export async function POST(request: NextRequest) {
  const form = await request.formData();
  const next = safeUrl(String(form.get("next") ?? "/"), requestOrigin(request.headers));
  const session = await auth();

  await signOut({ redirect: false });

  const issuer = process.env.AUTH_KEYCLOAK_ISSUER;
  if (!issuer || !session?.idToken) return NextResponse.redirect(next, 303);

  const done = new URL(platformUrl("/logout/done"));
  done.searchParams.set("next", next);
  const logout = new URL(`${issuer}/protocol/openid-connect/logout`);
  logout.searchParams.set("id_token_hint", session.idToken);
  logout.searchParams.set("post_logout_redirect_uri", done.toString());
  return NextResponse.redirect(logout, 303);
}
