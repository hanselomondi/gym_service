import "server-only";

import createClient, { type Middleware } from "openapi-fetch";

import { auth } from "@/auth";

import type { components, paths } from "./api-types";

export type Problem = {
  type: string;
  title: string;
  status: number;
  detail?: string;
  errors?: Record<string, string[]>;
};

export type Me = components["schemas"]["Me"];
export type GymMembership = components["schemas"]["GymMembership"];

/**
 * Typed client for the Django API, generated from backend/openapi.yaml.
 * Server-only: it attaches the user's access token, which never reaches the browser.
 * Pass `gym` to act on one gym (sent as the X-Gym header).
 */
export async function api(gym?: string) {
  const session = await auth();
  const withAuth: Middleware = {
    onRequest({ request }) {
      if (session?.accessToken) request.headers.set("Authorization", `Bearer ${session.accessToken}`);
      if (gym) request.headers.set("X-Gym", gym);
      return request;
    },
  };
  const client = createClient<paths>({ baseUrl: process.env.API_URL ?? "http://localhost:8000", cache: "no-store" });
  client.use(withAuth);
  return client;
}
