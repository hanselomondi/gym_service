"use server";

import { refresh } from "next/cache";

import { api, type Event, type EventRegistration, type EventRequest } from "@/lib/api";
import type { Problem } from "@/lib/problem";

/**
 * Event actions for members (their own spot) and staff (running events and spots).
 * The API checks roles, spots and prices; these only relay and refresh.
 */
type Result<T> = { ok: true; data: T } | { ok: false; problem: Problem };

const unknownAction: Result<never> = {
  ok: false,
  problem: { title: "Unknown action", status: 400 },
};

function done<T>(data: T | undefined, error: unknown, { reload = true } = {}): Result<T> {
  if (error || data === undefined) return { ok: false, problem: error as Problem };
  if (reload) refresh();
  return { ok: true, data };
}

/** Take a spot. Paid events send an M-Pesa prompt to `phone_number` (default: their own). */
export async function joinEvent(
  slug: string,
  id: string,
  phone_number = "",
): Promise<Result<Event>> {
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/events/{id}/register/", {
    params: { path: { id } },
    body: phone_number ? { phone_number } : {},
  });
  // A pending prompt refreshes once it settles (see checkEventPayment).
  return done(data, error, { reload: data?.my_registration?.state !== "awaiting_payment" });
}

export async function leaveEvent(slug: string, id: string): Promise<Result<Event>> {
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/events/{id}/leave/", {
    params: { path: { id } },
  });
  return done(data, error);
}

/** Asks M-Pesa about the member's pending prompt. Refreshes the page once it has settled. */
export async function checkEventPayment(slug: string, id: string): Promise<Result<Event>> {
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/events/{id}/check-payment/", {
    params: { path: { id } },
  });
  return done(data, error, { reload: data?.my_registration?.state !== "awaiting_payment" });
}

/** Adds an event (as a draft), or changes one. */
export async function saveEvent(
  slug: string,
  id: string | null,
  body: EventRequest,
): Promise<Result<Event>> {
  const client = await api(slug);
  const { data, error } = id
    ? await client.PATCH("/api/v1/events/{id}/", { params: { path: { id } }, body })
    : await client.POST("/api/v1/events/", { body });
  return done(data, error);
}

/** Publishes or cancels an event (from its `available_transitions`). */
export async function runEventTransition(
  slug: string,
  id: string,
  transition: string,
  reason = "",
): Promise<Result<Event>> {
  if (!/^[a-z_]+$/.test(transition)) return unknownAction;
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/events/{id}/transitions/{transition}/", {
    params: { path: { id, transition } },
    body: { reason },
  });
  return done(data, error);
}

/** Staff give someone a spot, with the cash or M-Pesa code received for a paid event. */
export async function giveSpot(
  slug: string,
  id: string,
  body: {
    member: string;
    method?: "cash" | "mpesa_code";
    amount_kes?: number;
    mpesa_receipt?: string;
  },
): Promise<Result<EventRegistration>> {
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/events/{id}/registrations/", {
    params: { path: { id } },
    body,
  });
  return done(data, error);
}

/** The gym cancels someone's spot; a paid one becomes a refund to send. */
export async function cancelSpot(
  slug: string,
  id: string,
  reason = "",
): Promise<Result<EventRegistration>> {
  const client = await api(slug);
  const { data, error } = await client.POST(
    "/api/v1/event-registrations/{id}/transitions/{transition}/",
    {
      params: { path: { id, transition: "cancel" } },
      body: { reason },
    },
  );
  return done(data, error);
}

/** After sending a refund yourself: `note` says how, e.g. the M-Pesa code. */
export async function markRefunded(
  slug: string,
  id: string,
  note: string,
): Promise<Result<EventRegistration>> {
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/event-registrations/{id}/refunded/", {
    params: { path: { id } },
    body: { note },
  });
  return done(data, error);
}
