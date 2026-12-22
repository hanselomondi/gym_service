"use server";

import { refresh } from "next/cache";

import { api } from "@/lib/api";
import type { components } from "@/lib/api-types";
import type { Problem } from "@/lib/problem";

/** Campaign actions for admins. The API checks the audience, the allowance and the time. */
type Result<T> = { ok: true; data: T } | { ok: false; problem: Problem };

type CampaignRequest = components["schemas"]["CampaignWriteRequest"];
type ReachRequest = components["schemas"]["ReachRequestRequest"];

/** How many people a message would reach, and how many SMS it would take. */
export async function countReach(slug: string, body: ReachRequest) {
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/campaigns/reach/", { body });
  if (error || !data) return { ok: false, problem: error as Problem } as const;
  return { ok: true, data } as const;
}

export async function sendCampaign(slug: string, body: CampaignRequest) {
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/campaigns/", { body });
  if (error || !data) return { ok: false, problem: error as Problem } as Result<never>;
  refresh();
  return { ok: true, data } as const;
}

export async function cancelCampaign(slug: string, id: string) {
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/campaigns/{id}/transitions/{transition}/", {
    params: { path: { id, transition: "cancel" } },
    body: { reason: "" },
  });
  if (error || !data) return { ok: false, problem: error as Problem } as Result<never>;
  refresh();
  return { ok: true, data } as const;
}
