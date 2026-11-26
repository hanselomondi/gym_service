import Link from "next/link";
import { Suspense } from "react";

import { api, type Problem } from "@/lib/api";

/** People in one gym. Only the gym's admins may see this list; the API enforces it. */
export default function GymPage({ params }: PageProps<"/g/[slug]">) {
  return (
    <Suspense fallback={<p className="text-slate-500">Loading…</p>}>
      <GymPeople params={params} />
    </Suspense>
  );
}

async function GymPeople({ params }: { params: PageProps<"/g/[slug]">["params"] }) {
  const { slug } = await params;
  const client = await api(slug);
  const { data, error, response } = await client.GET("/api/v1/memberships/");

  return (
    <section className="space-y-6">
      <Link href="/" className="text-sm text-blue-700 hover:underline">
        ← Your gyms
      </Link>
      <h1 className="text-2xl font-semibold">People at {slug}</h1>

      {error ? (
        <div role="alert" className="rounded-md border border-amber-300 bg-amber-50 px-4 py-3 text-amber-900">
          <p className="font-medium">{(error as unknown as Problem).title}</p>
          <p className="text-sm">
            {response.status === 403
              ? "Only this gym's admins can see its list of people."
              : (error as unknown as Problem).detail}
          </p>
        </div>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-2 font-medium">Name</th>
                <th className="px-4 py-2 font-medium">Role</th>
                <th className="px-4 py-2 font-medium">State</th>
                <th className="px-4 py-2 font-medium">Possible actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {data?.results.map((m) => (
                <tr key={m.id}>
                  <td className="px-4 py-2">
                    {[m.user.first_name, m.user.last_name].filter(Boolean).join(" ") || m.user.email}
                  </td>
                  <td className="px-4 py-2">{m.role}</td>
                  <td className="px-4 py-2">{m.state}</td>
                  <td className="px-4 py-2 text-slate-600">{m.available_transitions.join(", ") || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
