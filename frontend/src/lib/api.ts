import "server-only";

import createClient, { type Middleware } from "openapi-fetch";

import { auth } from "@/auth";

import type { components, paths } from "./api-types";

export type { Problem } from "./problem";

export type Me = components["schemas"]["Me"];
export type GymMembership = components["schemas"]["GymMembership"];
export type PublicGym = components["schemas"]["PublicGym"];
export type InvitationSummary = components["schemas"]["InvitationSummary"];
export type PublicInvitation = components["schemas"]["PublicInvitation"];
export type OnboardPersonRequest = components["schemas"]["OnboardPersonRequest"];
export type Plan = components["schemas"]["Plan"];
export type PlanRequest = components["schemas"]["PlanRequest"];
export type PublicPlan = components["schemas"]["PublicPlan"];
export type Subscription = components["schemas"]["Subscription"];
export type SubscriptionDetail = components["schemas"]["SubscriptionDetail"];
export type MySubscription = components["schemas"]["MySubscription"];
export type Eligibility = components["schemas"]["Eligibility"];
export type Dependant = components["schemas"]["Dependant"];
export type Payment = components["schemas"]["Payment"];
export type MyPayment = components["schemas"]["MyPayment"];
export type PaymentQuote = components["schemas"]["Quote"];
export type DaySummary = components["schemas"]["DaySummary"];
export type VisitRequest = components["schemas"]["VisitRequest"];
export type VisitSummary = components["schemas"]["VisitSummary"];
export type PublicVisitRequest = components["schemas"]["PublicVisitRequest"];
export type ClassType = components["schemas"]["ClassType"];
export type ClassTypeRequest = components["schemas"]["ClassTypeRequest"];
export type ScheduleItem = components["schemas"]["ScheduleItem"];
export type AddScheduleItemRequest = components["schemas"]["AddScheduleItemRequest"];
export type ChangeScheduleItemRequest = components["schemas"]["PatchedChangeScheduleItemRequest"];
export type PublicTimetable = components["schemas"]["PublicTimetable"];
export type Event = components["schemas"]["Event"];
export type EventRequest = components["schemas"]["EventWriteRequest"];
export type PublicEvent = components["schemas"]["PublicEvent"];
export type EventRegistration = components["schemas"]["Registration"];

/**
 * openapi-fetch hands `fetch` a Request object. On the server, Next's patched fetch rebuilds
 * such a Request from its body stream and the body can arrive empty (seen with POSTs from
 * server actions). Passing the URL and an init with the body as text avoids that path.
 */
async function fetchWithPlainBody(request: Request): Promise<Response> {
  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  return fetch(request.url, {
    method: request.method,
    headers: request.headers,
    body: hasBody ? await request.text() : undefined,
    signal: request.signal,
    cache: "no-store",
  });
}

/**
 * Typed client for the Django API, generated from backend/openapi.yaml.
 * Server-only: it attaches the user's access token, which never reaches the browser.
 * Pass `gym` to act on one gym (sent as the X-Gym header).
 */
export async function api(gym?: string) {
  const session = await auth();
  const withAuth: Middleware = {
    onRequest({ request }) {
      if (session?.accessToken)
        request.headers.set("Authorization", `Bearer ${session.accessToken}`);
      if (gym) request.headers.set("X-Gym", gym);
      return request;
    },
  };
  const client = createClient<paths>({
    baseUrl: process.env.API_URL ?? "http://localhost:8000",
    fetch: fetchWithPlainBody,
  });
  client.use(withAuth);
  return client;
}

/** Client for the unauthenticated /public/ endpoints (a gym's public site). Sends no token. */
export function publicApi() {
  return createClient<paths>({
    baseUrl: process.env.API_URL ?? "http://localhost:8000",
    fetch: fetchWithPlainBody,
  });
}
