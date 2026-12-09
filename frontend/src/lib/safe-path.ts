/**
 * Turn a redirect target into a path on this site, or `fallback` if it points anywhere else.
 * Accepts "/g/ironworks/me" and same-origin absolute URLs (Auth.js passes callbackUrl that way);
 * rejects other origins, protocol-relative "//evil.example" and anything unparsable.
 */
export function safePath(value: string | null | undefined, origin: string, fallback = "/"): string {
  if (!value) return fallback;
  if (value.startsWith("//") || value.startsWith("/\\")) return fallback;
  let url: URL;
  try {
    url = new URL(value, origin);
  } catch {
    return fallback;
  }
  if (url.origin !== new URL(origin).origin) return fallback;
  return `${url.pathname}${url.search}${url.hash}` || fallback;
}
