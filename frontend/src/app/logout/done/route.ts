import { type NextRequest, NextResponse } from "next/server";

import { platformOrigin, safeUrl } from "@/lib/hosts";

/** GET /logout/done?next=…: where Keycloak returns after logging out; forwards to `next`. */
export function GET(request: NextRequest) {
  const next = safeUrl(request.nextUrl.searchParams.get("next"), platformOrigin());
  return NextResponse.redirect(next, 303);
}
