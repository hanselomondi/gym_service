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

// --- Plans and subscriptions ----------------------------------------------------------

/** Puts someone on a plan. The subscription waits for its first payment. */
export async function subscribePerson(
  slug: string,
  member: string,
  plan: string,
  holderUsesSeat: boolean,
): Promise<ActionResult> {
  const client = await api(slug);
  const { error } = await client.POST("/api/v1/subscriptions/", {
    body: { member, plan, holder_uses_seat: holderUsesSeat },
  });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true };
}

/** Moves someone to another plan from their next renewal. */
export async function changeSubscriptionPlan(
  slug: string,
  id: string,
  plan: string,
  reason: string,
): Promise<ActionResult> {
  const client = await api(slug);
  const { error } = await client.POST("/api/v1/subscriptions/{id}/change-plan/", {
    params: { path: { id } },
    body: { plan, reason },
  });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true };
}

const TRANSITION_PATHS = {
  subscription: "/api/v1/subscriptions/{id}/transitions/{transition}/",
  dependant: "/api/v1/dependants/{id}/transitions/{transition}/",
  eligibility: "/api/v1/eligibilities/{id}/transitions/{transition}/",
} as const;

/** Runs a transition the API listed in `available_transitions` (suspend, cancel, remove, revoke…). */
export async function runTransition(
  slug: string,
  kind: keyof typeof TRANSITION_PATHS,
  id: string,
  transition: string,
  reason = "",
): Promise<ActionResult> {
  if (!/^[a-z_]+$/.test(transition)) {
    return { ok: false, problem: { title: "Unknown action", status: 400 } };
  }
  const client = await api(slug);
  const { error } = await client.POST(TRANSITION_PATHS[kind], {
    params: { path: { id, transition } },
    body: { reason },
  });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true };
}

/** Adds someone to a family subscription; they get a seat from the next period. */
export async function addDependant(
  slug: string,
  body: { subscription: string; first_name: string; last_name: string; phone_number: string },
): Promise<ActionResult> {
  const client = await api(slug);
  const { error } = await client.POST("/api/v1/dependants/", { body });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true };
}

/** Records an ID an admin has checked in person (student ID, or age proof). */
export async function addEligibility(
  slug: string,
  body: {
    member: string;
    rule: "student_id" | "age_under";
    id_type: string;
    id_last4: string;
    card_expiry?: string | null;
    date_of_birth?: string | null;
  },
): Promise<ActionResult> {
  const client = await api(slug);
  const { error } = await client.POST("/api/v1/eligibilities/", { body });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true };
}
