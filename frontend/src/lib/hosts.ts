/**
 * Where things live.
 *
 * The platform (sign-in, the gym picker, set-password links) is at AUTH_URL, for example
 * https://dev.gymplatform.co.ke. Each gym has its own subdomain of it, for example
 * https://ironworks.dev.gymplatform.co.ke, which proxy.ts serves from app/g/[slug]. Inside a
 * gym's pages, links are paths on the gym's own host ("/admin/people"); only links that cross
 * between hosts use the helpers here.
 *
 * Kept free of Next.js imports so proxy.ts, route handlers and tests can all use it.
 */

/** Subdomains that are never gyms. Matches apps/tenancy/models.py RESERVED_SLUGS. */
const RESERVED = new Set(["www", "api", "auth", "docs", "app", "admin", "mail", "static"]);
/** A gym slug, as the backend allows it (apps/tenancy/models.py slug_validator). */
const SLUG = /^[a-z0-9](?:[a-z0-9-]{0,48}[a-z0-9])?$/;

function platform(): URL {
  return new URL(process.env.AUTH_URL || "http://app.localhost:3000");
}

export function platformOrigin(): string {
  return platform().origin;
}

/** An absolute URL on the platform, e.g. platformUrl("/login"). */
export function platformUrl(path: string): string {
  return new URL(path, platform()).toString();
}

export function gymOrigin(slug: string): string {
  const { protocol, host } = platform();
  return `${protocol}//${slug}.${host}`;
}

/** An absolute URL on a gym's site, e.g. gymUrl("ironworks", "/admin"). */
export function gymUrl(slug: string, path = "/"): string {
  return new URL(path, gymOrigin(slug)).toString();
}

/**
 * The gym a host belongs to ("ironworks.app.localhost" → "ironworks"), or null for the
 * platform's own host and any other host.
 */
export function gymSlugFromHost(host: string | null | undefined): string | null {
  if (!host) return null;
  const suffix = `.${platform().host}`;
  const lower = host.toLowerCase();
  if (!lower.endsWith(suffix)) return null;
  const sub = lower.slice(0, -suffix.length);
  return SLUG.test(sub) && !RESERVED.has(sub) ? sub : null;
}

/** The host the visitor asked for. Caddy and Render pass the Host header through. */
export function requestHost(headers: Headers): string | null {
  return headers.get("x-forwarded-host") ?? headers.get("host");
}

/**
 * The public origin of a request: its gym's, or else the platform's. Never the request's own
 * origin, which behind a proxy is the internal one (http://web:3000).
 */
export function requestOrigin(headers: Headers): string {
  const slug = gymSlugFromHost(requestHost(headers));
  return slug ? gymOrigin(slug) : platformOrigin();
}

/** True for the platform's origin and its gyms' origins. */
export function isOurOrigin(origin: string): boolean {
  if (origin === platformOrigin()) return true;
  let url: URL;
  try {
    url = new URL(origin);
  } catch {
    return false;
  }
  return url.protocol === platform().protocol && gymSlugFromHost(url.host) !== null;
}

/**
 * Turn a redirect target into an absolute URL on the platform or one of its gyms, or
 * `fallback` if it points anywhere else. Paths resolve against `base`, the page they came
 * from. Rejects other origins, protocol-relative "//evil.example" and anything unparsable.
 */
export function safeUrl(
  value: string | null | undefined,
  base: string,
  fallback = new URL("/", base).toString(),
): string {
  if (!value) return fallback;
  if (value.startsWith("//") || value.startsWith("/\\")) return fallback;
  let url: URL;
  try {
    url = new URL(value, base);
  } catch {
    return fallback;
  }
  return isOurOrigin(url.origin) ? url.toString() : fallback;
}

/** Sign in on the platform (Keycloak), then come back to `path` on the gym's site. */
export function signInUrl(slug: string, path = "/"): string {
  return platformUrl(`/login?callbackUrl=${encodeURIComponent(gymUrl(slug, path))}`);
}

/**
 * Domain for the session cookie, so signing in on the platform also signs you in on every
 * gym's subdomain. Undefined (a host-only cookie) for a bare "localhost" or an IP address,
 * where browsers won't share cookies across subdomains anyway.
 */
export function sessionCookieDomain(): string | undefined {
  const { hostname } = platform();
  if (!hostname.includes(".") || /^[\d.]+$/.test(hostname) || hostname.startsWith("[")) {
    return undefined;
  }
  return hostname;
}
