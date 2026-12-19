import "server-only";

import { headers } from "next/headers";

/**
 * Headers that tell the API who the visitor is, for its per-visitor rate limits on public
 * endpoints. Every API call comes from this server, so without them all visitors would
 * share one limit. Render and Caddy put the visitor's address first in X-Forwarded-For.
 */
export async function visitorHeaders(): Promise<Record<string, string>> {
  const h = await headers();
  const ip = (h.get("x-forwarded-for") ?? "").split(",")[0].trim() || h.get("x-real-ip") || "";
  return ip ? { "X-Visitor-IP": ip } : {};
}
