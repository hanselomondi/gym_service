import NextAuth, { type DefaultSession } from "next-auth";
import Keycloak from "next-auth/providers/keycloak";

/**
 * Keycloak login for the Next.js server (backend-for-frontend).
 *
 * Tokens live in the encrypted, httpOnly session cookie. Server code reads the
 * access token through `auth()`; the browser never receives it, because
 * `/api/auth/session` is filtered (see app/api/auth/[...nextauth]/route.ts).
 *
 * Env: AUTH_SECRET, AUTH_KEYCLOAK_ID, AUTH_KEYCLOAK_SECRET, AUTH_KEYCLOAK_ISSUER.
 */

declare module "next-auth" {
  interface Session {
    accessToken?: string;
    /** Sent to Keycloak on logout so its session ends too. Server-only, like accessToken. */
    idToken?: string;
    error?: "RefreshTokenError";
    user: DefaultSession["user"];
  }
}

type StoredToken = {
  access_token?: string;
  id_token?: string;
  refresh_token?: string;
  expires_at?: number; // seconds since epoch
  error?: "RefreshTokenError";
};

async function refresh(token: StoredToken): Promise<StoredToken> {
  if (!token.refresh_token) return { ...token, error: "RefreshTokenError" };
  const response = await fetch(
    `${process.env.AUTH_KEYCLOAK_ISSUER}/protocol/openid-connect/token`,
    {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({
        grant_type: "refresh_token",
        refresh_token: token.refresh_token,
        client_id: process.env.AUTH_KEYCLOAK_ID ?? "",
        client_secret: process.env.AUTH_KEYCLOAK_SECRET ?? "",
      }),
    },
  );
  const body = await response.json();
  if (!response.ok) return { ...token, error: "RefreshTokenError" };
  return {
    access_token: body.access_token,
    id_token: body.id_token ?? token.id_token,
    refresh_token: body.refresh_token ?? token.refresh_token,
    expires_at: Math.floor(Date.now() / 1000) + body.expires_in,
  };
}

/** Paths that need a signed-in user: a gym's member, admin and staff areas, and /enter. */
export const PROTECTED_PATH = /^\/g\/[^/]+\/(me|admin|staff|enter)(\/|$)/;

export const { handlers, auth, signIn, signOut } = NextAuth({
  providers: [Keycloak],
  session: { strategy: "jwt" },
  trustHost: true, // behind Render's proxy
  // Signed-out visitors of a protected page go straight to Keycloak (app/login/route.ts),
  // not to Auth.js's built-in provider-picker page.
  pages: { signIn: "/login" },
  callbacks: {
    async jwt({ token, account }) {
      const stored = token as typeof token & StoredToken;
      if (account) {
        return {
          ...token,
          access_token: account.access_token,
          id_token: account.id_token,
          refresh_token: account.refresh_token,
          expires_at: account.expires_at,
        };
      }
      // Refresh 30 seconds early so a request never leaves with an expiring token.
      if (stored.expires_at && Date.now() / 1000 < stored.expires_at - 30) return token;
      return { ...token, ...(await refresh(stored)) };
    },
    async session({ session, token }) {
      const stored = token as typeof token & StoredToken;
      session.accessToken = stored.access_token;
      session.idToken = stored.id_token;
      session.error = stored.error;
      return session;
    },
    // Used by proxy.ts: member, admin and staff areas need a signed-in user.
    // A gym's public site (/g/<slug>) and the home page stay public.
    authorized({ auth, request }) {
      if (PROTECTED_PATH.test(request.nextUrl.pathname)) return !!auth?.user && !auth.error;
      return true;
    },
  },
});
