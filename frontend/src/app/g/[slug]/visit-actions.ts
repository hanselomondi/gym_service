"use server";

import { publicApi, type PublicVisitRequest } from "@/lib/api";
import type { Problem } from "@/lib/problem";
import { visitorHeaders } from "@/lib/visitor";

export type VisitAsk = {
  name: string;
  phone_number: string;
  preferred_day: string;
  part_of_day: "morning" | "afternoon" | "evening";
  website?: string;
};

type Result = { ok: true; data: PublicVisitRequest } | { ok: false; problem: Problem };

/** "Book a free visit" on a gym's public site. Public: no sign-in. */
export async function requestVisit(slug: string, body: VisitAsk): Promise<Result> {
  const { data, error } = await publicApi().POST("/api/v1/public/gyms/{slug}/visit-requests/", {
    params: { path: { slug } },
    body,
    headers: await visitorHeaders(),
  });
  if (error || !data) return { ok: false, problem: (error ?? {}) as Problem };
  return { ok: true, data };
}
