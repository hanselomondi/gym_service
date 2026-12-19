"use server";

import { publicApi } from "@/lib/api";
import type { Problem } from "@/lib/problem";
import { visitorHeaders } from "@/lib/visitor";

export type AcceptResult = { ok: true } | { ok: false; problem: Problem };

/** Sets the password for a set-password link. Public: the link's token is the credential. */
export async function acceptInvitation(token: string, password: string): Promise<AcceptResult> {
  const { error, response } = await publicApi().POST("/api/v1/public/invitations/{token}/accept/", {
    params: { path: { token } },
    body: { password },
    headers: await visitorHeaders(),
  });
  if (error || !response.ok) return { ok: false, problem: (error ?? {}) as Problem };
  return { ok: true };
}
