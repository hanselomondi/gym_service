import { type NextFetchEvent, type NextRequest, NextResponse } from "next/server";

import type { NextAuthRequest } from "next-auth";

import { auth } from "@/auth";
import { gymSlugFromHost, gymUrl, platformUrl, requestHost, signInUrl } from "@/lib/hosts";

/** Old and shared links: /g/<slug>/<rest> now lives at <slug>.<platform>/<rest>. */
const GYM_PATH = /^\/g\/([^/]+)(\/.*)?$/;
/** Areas of a gym that need a signed-in user. */
const SIGNED_IN_AREA = /^\/(me|admin|staff|enter|inbox)(\/|$)/;
/** Pages that only exist on the platform host. */
const PLATFORM_PAGE = /^\/(login|activate)(\/|$)/;
/** Served as they are on every host. */
const ANY_HOST =
  /^\/(logout|api|_next|__nextjs)(\/|$)|^\/(sw\.js|manifest\.webmanifest|[\w-]+\.png)$/;

/**
 * Runs on every page request.
 *
 * Auth.js (the `auth` wrapper) refreshes expiring tokens and writes the updated session cookie.
 * Then this routes by host:
 * - a gym's host (ironworks.app.localhost) serves that gym's pages from app/g/[slug], so
 *   "/admin" there is app/g/[slug]/admin. Signed-out visitors of its member, staff and admin
 *   areas go to sign in on the platform and come back;
 * - any other host is the platform: sign-in, the gym picker and set-password links.
 */
export function proxy(request: NextRequest, event: NextFetchEvent) {
  // Auth.js hands the handler a copy of the request with AUTH_URL's origin, but Next only
  // treats a rewrite as internal when it keeps the original request's host.
  const ownOrigin = request.nextUrl.origin;
  // Typed as a proxy handler (request, event) so `auth` picks its middleware overload.
  const handler: Middleware = (authed) => route(authed, ownOrigin);
  const withAuth = auth(handler);
  return withAuth(request, event);
}

type Middleware = (request: NextAuthRequest, event: NextFetchEvent) => Response;

function route(request: NextAuthRequest, ownOrigin: string): Response {
  const { pathname, search } = request.nextUrl;

  const legacy = GYM_PATH.exec(pathname);
  if (legacy) return NextResponse.redirect(gymUrl(legacy[1], `${legacy[2] ?? "/"}${search}`), 308);

  const slug = gymSlugFromHost(requestHost(request.headers));
  if (!slug || ANY_HOST.test(pathname)) return NextResponse.next();

  if (PLATFORM_PAGE.test(pathname)) {
    const url = new URL(platformUrl(pathname));
    for (const [key, value] of request.nextUrl.searchParams) {
      // A path to come back to is a path on this gym's site.
      url.searchParams.append(key, key === "callbackUrl" ? gymUrl(slug, value) : value);
    }
    return NextResponse.redirect(url);
  }

  if (SIGNED_IN_AREA.test(pathname) && (!request.auth?.user || request.auth.error)) {
    return NextResponse.redirect(signInUrl(slug, `${pathname}${search}`));
  }

  const internal = `/g/${slug}${pathname === "/" ? "" : pathname}${search}`;
  return NextResponse.rewrite(new URL(internal, ownOrigin));
}

export const config = {
  matcher: ["/((?!api/auth|_next/static|_next/image|favicon.ico).*)"],
};
