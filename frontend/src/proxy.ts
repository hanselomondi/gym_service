/**
 * Runs Auth.js on every page request: refreshes expiring tokens and writes the
 * updated session cookie, and sends signed-out visitors of /g/* to sign in.
 */
export { auth as proxy } from "@/auth";

export const config = {
  matcher: ["/((?!api/auth|_next/static|_next/image|favicon.ico).*)"],
};
