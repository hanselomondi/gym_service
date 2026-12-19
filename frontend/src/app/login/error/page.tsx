import type { Metadata } from "next";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { ButtonAnchor } from "@/components/ui/button";
import { Eyebrow, Heading } from "@/components/ui/primitives";
import { platformOrigin, platformUrl, safeUrl } from "@/lib/hosts";
import { getMe } from "@/lib/session";

export const metadata: Metadata = { title: "Sign in", robots: { index: false } };

/**
 * /login/error: where Auth.js sends a sign-in that didn't finish (pages.error in auth.ts).
 *
 * The usual cause is harmless: pressing Back after signing in returns to Keycloak's page,
 * which sees the open session and replays an old sign-in response. Someone signed in goes
 * on to where they were heading (their gym's /enter sends them to their area by role).
 * Anyone else gets a plain "sign in again", never a server error.
 */
export default function SignInErrorPage({ searchParams }: PageProps<"/login/error">) {
  return (
    <main className="mx-auto flex min-h-screen max-w-[560px] flex-col justify-center gap-6 px-6 py-16 max-sm:px-4">
      <Suspense fallback={null}>
        <SignInError searchParams={searchParams} />
      </Suspense>
    </main>
  );
}

async function SignInError({ searchParams }: Pick<PageProps<"/login/error">, "searchParams">) {
  const [query, jar, me] = await Promise.all([searchParams, cookies(), getMe()]);
  // Auth.js keeps the address the sign-in started from (lib/hosts.ts checks it is ours).
  const stored =
    jar.get("__Secure-authjs.callback-url")?.value ?? jar.get("authjs.callback-url")?.value;
  const origin = platformOrigin();
  const target = safeUrl(stored, origin, platformUrl("/"));

  if (me) redirect(target === platformUrl("/login/error") ? platformUrl("/") : target);

  const retry = `/login?callbackUrl=${encodeURIComponent(target)}`;
  return (
    <>
      <Eyebrow>Sign in</Eyebrow>
      <Heading as="h1" size="section">
        Sign-in didn&apos;t finish
      </Heading>
      <p className="m-0 leading-relaxed text-ink-soft">
        This can happen after using the browser&apos;s Back button during sign-in, or if the sign-in
        page was open for a long time. Please sign in again.
      </p>
      <div>
        {/* A plain link: see ButtonAnchor for why links into sign-in don't use <Link>. */}
        <ButtonAnchor href={retry} size="lg">
          Sign in again
        </ButtonAnchor>
      </div>
      {typeof query.error === "string" && (
        <p className="m-0 font-mono text-xs text-faint">Code: {query.error}</p>
      )}
    </>
  );
}
