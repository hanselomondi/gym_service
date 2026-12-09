import type { NextRequest } from "next/server";

/**
 * The public origin of this site. Behind a proxy (Render, the local Caddy stack) the
 * request's own origin is the internal one, so AUTH_URL wins when it is set.
 */
export function siteOrigin(request: NextRequest): string {
  if (process.env.AUTH_URL) return new URL(process.env.AUTH_URL).origin;
  const host = request.headers.get("x-forwarded-host");
  const proto = request.headers.get("x-forwarded-proto") ?? "http";
  return host ? `${proto}://${host}` : request.nextUrl.origin;
}
