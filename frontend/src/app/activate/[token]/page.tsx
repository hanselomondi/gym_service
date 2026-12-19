import type { Metadata } from "next";
import { Suspense } from "react";

import { Skeleton } from "@/components/app/skeleton";
import { buttonClasses } from "@/components/ui/button";
import { Card, Eyebrow, Heading } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { publicApi } from "@/lib/api";
import { gymUrl } from "@/lib/hosts";
import type { Problem } from "@/lib/problem";

import { ActivateForm } from "./activate-form";

export const metadata: Metadata = {
  title: "Set your password",
  // The token in the address is a credential: never send it on to other sites, never index it.
  referrer: "no-referrer",
  robots: { index: false, follow: false },
};

/**
 * /activate/<token>: where the set-password link in an onboarding SMS or email lands.
 * Public, because the person has no password yet.
 */
export default function ActivatePage({ params }: PageProps<"/activate/[token]">) {
  return (
    <main className="mx-auto flex min-h-screen max-w-[520px] flex-col justify-center gap-6 px-6 py-16 max-sm:px-4">
      <Suspense fallback={<Skeleton lines={5} />}>
        <Activate params={params} />
      </Suspense>
    </main>
  );
}

async function Activate({ params }: Pick<PageProps<"/activate/[token]">, "params">) {
  const { token } = await params;
  const { data, error, response } = await publicApi().GET("/api/v1/public/invitations/{token}/", {
    params: { path: { token } },
  });

  if (response.status === 404 || response.status === 400) {
    return (
      <Message eyebrow="Set your password" title="This link doesn't work">
        Check that you opened the whole link from your message. If it still doesn&apos;t work, ask
        your gym to send you a new one.
      </Message>
    );
  }
  if (error || !data) return <ProblemNotice problem={error as Problem} />;

  const signIn = gymUrl(data.gym_slug, "/enter");
  if (data.state === "expired") {
    return (
      <Message eyebrow={data.gym_name} title="This link has expired">
        Links work for 48 hours. Ask {data.gym_name} to send you a new one.
      </Message>
    );
  }
  if (data.state === "used") {
    return (
      <Message eyebrow={data.gym_name} title="This link has been used" signIn={signIn}>
        If you&apos;ve already set your password, sign in as{" "}
        <span className="font-mono text-ink">{data.username}</span>. If {data.gym_name} sent you a
        newer link, use that one.
      </Message>
    );
  }

  return (
    <Card className="flex flex-col gap-5 p-7 max-sm:p-5">
      <div className="flex flex-col gap-2.5">
        <Eyebrow>{data.gym_name}</Eyebrow>
        <Heading as="h1" size="section">
          Set your password
        </Heading>
        <p className="m-0 leading-relaxed text-ink-soft">
          Hi {data.first_name}, choose a password for your account. You&apos;ll sign in with{" "}
          <span className="font-mono text-ink">{data.username}</span>.
        </p>
      </div>
      <ActivateForm
        token={token}
        username={data.username}
        gymName={data.gym_name}
        signIn={signIn}
      />
    </Card>
  );
}

function Message({
  eyebrow,
  title,
  signIn,
  children,
}: {
  eyebrow: string;
  title: string;
  signIn?: string;
  children: React.ReactNode;
}) {
  return (
    <Card className="flex flex-col gap-4 p-7 max-sm:p-5">
      <Eyebrow>{eyebrow}</Eyebrow>
      <Heading as="h1" size="section">
        {title}
      </Heading>
      <p className="m-0 leading-relaxed text-ink-soft">{children}</p>
      {signIn && (
        // A plain link: sign-in redirects to Keycloak, which a prefetch can't follow.
        <a href={signIn} className={buttonClasses("primary") + " self-start"}>
          Sign in
        </a>
      )}
    </Card>
  );
}
