"use server";

import { refresh } from "next/cache";

import { api, type OnboardPersonRequest } from "@/lib/api";
import type { Problem } from "@/lib/problem";

export type ActionResult = { ok: true } | { ok: false; problem: Problem };

/**
 * Runs a state transition on a gym membership (deactivate, reactivate, activate).
 * The API checks the person's role and the membership's current state; this only relays
 * the request and refreshes the page so the new state and actions show.
 */
export async function runMembershipTransition(
  slug: string,
  id: string,
  transition: string,
  reason = "",
): Promise<ActionResult> {
  if (!/^[a-z_]+$/.test(transition)) {
    return { ok: false, problem: { title: "Unknown action", status: 400 } };
  }
  const client = await api(slug);
  const { error } = await client.POST("/api/v1/memberships/{id}/transitions/{transition}/", {
    params: { path: { id, transition } },
    body: { reason },
  });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true };
}

export type OnboardResult =
  { ok: true; id: string; state: string } | { ok: false; problem: Problem };

/**
 * Onboards a person: new people get a login and a set-password link; people who already
 * have an account (e.g. at another gym) are added straight away and told.
 */
export async function onboardPerson(
  slug: string,
  body: OnboardPersonRequest,
): Promise<OnboardResult> {
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/memberships/", { body });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true, id: data.id, state: data.state };
}

/** Sends a new set-password link; the previous one stops working. */
export async function resendInvitation(
  slug: string,
  id: string,
  channel?: "sms" | "email",
): Promise<ActionResult> {
  const client = await api(slug);
  const { error } = await client.POST("/api/v1/memberships/{id}/resend-invitation/", {
    params: { path: { id } },
    body: channel ? { channel } : {},
  });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true };
}
