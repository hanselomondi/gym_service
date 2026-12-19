"use server";

import { refresh } from "next/cache";

import { api, type VisitRequest } from "@/lib/api";
import type { Problem } from "@/lib/problem";

type Result = { ok: true; data: VisitRequest } | { ok: false; problem: Problem };

/**
 * Answer a visit request: `confirm` (with `visit_at`), `decline`, `visited` or `no_show`.
 * The API checks the state, the role and the time, and sends the SMS.
 */
export async function answerVisit(
  slug: string,
  id: string,
  transition: string,
  body: { visit_at?: string; reason?: string } = {},
): Promise<Result> {
  const client = await api(slug);
  const { data, error } = await client.POST(
    "/api/v1/visit-requests/{id}/transitions/{transition}/",
    {
      params: { path: { id, transition } },
      body,
    },
  );
  if (error || !data) return { ok: false, problem: (error ?? {}) as Problem };
  refresh();
  return { ok: true, data };
}
