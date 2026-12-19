import { redirect } from "next/navigation";
import { Suspense } from "react";

import { ButtonAnchor } from "@/components/ui/button";
import { Card, Eyebrow, Heading } from "@/components/ui/primitives";
import { StatusPill } from "@/components/ui/status-pill";
import { gymUrl } from "@/lib/hosts";
import { areaFor, getMe } from "@/lib/session";

const ROLE_LABEL: Record<string, string> = {
  admin: "Admin",
  instructor: "Instructor",
  staff: "Staff",
  client: "Member",
};

/**
 * Platform home. Signed out: sign in. Signed in with one gym: straight to your area there.
 * Signed in with several gyms: pick one.
 */
export default function Home() {
  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col justify-center gap-8 px-8 py-16 max-sm:px-4">
      <Suspense fallback={null}>
        <HomeContent />
      </Suspense>
    </main>
  );
}

async function HomeContent() {
  const me = await getMe();

  if (!me) {
    return (
      <>
        <Eyebrow>Gym Platform</Eyebrow>
        <Heading as="h1" size="section" className="text-lime">
          Sign in to
          <br />
          your gym
        </Heading>
        <p className="m-0 max-w-[48ch] leading-relaxed text-muted">
          Use the account your gym created for you. New members join at their gym&apos;s front desk.
        </p>
        <div>
          <ButtonAnchor href="/login?callbackUrl=/" size="lg">
            Sign in
          </ButtonAnchor>
        </div>
      </>
    );
  }

  const gyms = me.gyms.filter((g) => g.state === "active");
  if (gyms.length === 1) redirect(gymUrl(gyms[0].gym_slug, areaFor(gyms[0].role)));

  return (
    <>
      <Eyebrow>Signed in as {me.first_name || me.username}</Eyebrow>
      <Heading as="h1" size="section">
        Your gyms
      </Heading>
      {gyms.length === 0 ? (
        <p className="m-0 leading-relaxed text-muted">
          You aren&apos;t part of any gym yet. Ask your gym&apos;s front desk to add you.
        </p>
      ) : (
        <Card>
          <ul className="m-0 list-none p-0">
            {gyms.map((gym) => (
              <li key={gym.id} className="border-b border-line last:border-b-0">
                {/* Each gym is on its own host, so these are plain links. */}
                <a
                  href={gymUrl(gym.gym_slug, areaFor(gym.role))}
                  className="flex min-h-16 items-center justify-between gap-4 px-6 hover:bg-surface-raised"
                >
                  <span className="text-base font-semibold">{gym.gym_name}</span>
                  <StatusPill tone="neutral" label={ROLE_LABEL[gym.role] ?? gym.role} />
                </a>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <form action="/logout" method="post">
        <input type="hidden" name="next" value="/" />
        <button type="submit" className="text-sm text-muted underline hover:text-lime">
          Log out
        </button>
      </form>
    </>
  );
}
