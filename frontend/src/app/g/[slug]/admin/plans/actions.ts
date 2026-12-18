"use server";

import { refresh } from "next/cache";

import { api, type PlanRequest } from "@/lib/api";
import type { Problem } from "@/lib/problem";

export type ActionResult = { ok: true } | { ok: false; problem: Problem };

/** Creates a plan, or edits one when `id` is given. A price change applies to future periods only. */
export async function savePlan(
  slug: string,
  id: string | null,
  body: PlanRequest,
): Promise<ActionResult> {
  const client = await api(slug);
  const { error } = id
    ? await client.PATCH("/api/v1/plans/{id}/", { params: { path: { id } }, body })
    : await client.POST("/api/v1/plans/", { body });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true };
}

/** Retires a plan; people on it move to `replacement` at their next renewal. */
export async function retirePlan(
  slug: string,
  id: string,
  replacement: string | null,
  reason: string,
): Promise<ActionResult> {
  const client = await api(slug);
  const { error } = await client.POST("/api/v1/plans/{id}/retire/", {
    params: { path: { id } },
    body: { replacement, reason },
  });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true };
}

/** Runs a plan transition listed in its `available_transitions` (e.g. reinstate). */
export async function runPlanTransition(
  slug: string,
  id: string,
  transition: string,
): Promise<ActionResult> {
  if (!/^[a-z_]+$/.test(transition))
    return { ok: false, problem: { title: "Unknown action", status: 400 } };
  const client = await api(slug);
  const { error } = await client.POST("/api/v1/plans/{id}/transitions/{transition}/", {
    params: { path: { id, transition } },
    body: {},
  });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true };
}
