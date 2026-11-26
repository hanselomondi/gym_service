import Link from "next/link";
import { Suspense } from "react";

import { auth } from "@/auth";
import { api, type Problem } from "@/lib/api";

import { signInAction, signOutAction } from "./actions";

const roleLabel: Record<string, string> = {
  admin: "Admin",
  instructor: "Instructor",
  staff: "Staff",
  client: "Member",
};

export default function Home() {
  return (
    <Suspense fallback={<p className="text-slate-500">Loading…</p>}>
      <HomeContent />
    </Suspense>
  );
}

/** Per-user content: rendered at request time, inside the Suspense boundary. */
async function HomeContent() {
  const session = await auth();

  if (!session?.user || session.error) {
    return (
      <section className="max-w-md space-y-4">
        <h1 className="text-2xl font-semibold">Sign in</h1>
        <p className="text-slate-600">
          {session?.error
            ? "Your session has ended. Sign in again to continue."
            : "Use the account your gym created for you."}
        </p>
        <form action={signInAction}>
          <button className="rounded-md bg-blue-700 px-4 py-2 font-medium text-white hover:bg-blue-800">
            Sign in
          </button>
        </form>
      </section>
    );
  }

  const client = await api();
  const { data: me, error } = await client.GET("/api/v1/me/");

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">
          {me ? `Hello, ${me.first_name || me.username}` : "Hello"}
          {me?.is_platform_admin && (
            <span className="ml-3 rounded-full border border-blue-700 px-2 py-0.5 align-middle text-xs text-blue-700">
              Platform admin
            </span>
          )}
        </h1>
        <form action={signOutAction}>
          <button className="rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-100">Sign out</button>
        </form>
      </div>

      {error && <ProblemNotice problem={error as unknown as Problem} />}

      {me && (
        <div className="space-y-2">
          <h2 className="text-sm font-medium uppercase tracking-wide text-slate-500">Your gyms</h2>
          {me.gyms.length === 0 ? (
            <p className="text-slate-600">You are not part of any gym yet. Ask your gym to add you.</p>
          ) : (
            <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white">
              {me.gyms.map((gym) => (
                <li key={gym.id}>
                  <Link href={`/g/${gym.gym_slug}`} className="flex items-center justify-between px-4 py-3 hover:bg-slate-50">
                    <span className="font-medium">{gym.gym_name}</span>
                    <span className="text-sm text-slate-600">
                      {roleLabel[gym.role] ?? gym.role}
                      {gym.state !== "active" && ` · ${gym.state}`}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}

function ProblemNotice({ problem }: { problem: Problem }) {
  return (
    <div role="alert" className="rounded-md border border-amber-300 bg-amber-50 px-4 py-3 text-amber-900">
      <p className="font-medium">{problem.title ?? "Something went wrong"}</p>
      {problem.detail && <p className="text-sm">{problem.detail}</p>}
    </div>
  );
}
