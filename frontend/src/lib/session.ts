import "server-only";

import { forbidden, notFound, redirect } from "next/navigation";
import { cache } from "react";

import { auth } from "@/auth";

import { api, type Me } from "./api";
import { signInUrl } from "./hosts";

export type GymRole = "admin" | "instructor" | "staff" | "client";
export type MyGym = Me["gyms"][number];

/** Where each role lands inside a gym: a path on the gym's own host. */
export function areaFor(role: GymRole | string): string {
  if (role === "admin") return "/admin";
  if (role === "instructor" || role === "staff") return "/staff";
  return "/me";
}

/** The signed-in user and their gyms, fetched once per request. Null when signed out. */
export const getMe = cache(async (): Promise<Me | null> => {
  const session = await auth();
  if (!session?.user || session.error) return null;
  const client = await api();
  const { data } = await client.GET("/api/v1/me/");
  return data ?? null;
});

/**
 * Gate for a gym area. Sends signed-out visitors to Keycloak, shows "not found" when the
 * person isn't part of this gym (so gym slugs can't be probed), and "forbidden" when their
 * role here isn't allowed. The API enforces the same rules; this only decides what to render.
 */
export async function requireGymRole(slug: string, roles: GymRole[]) {
  const me = await getMe();
  if (!me) redirect(signInUrl(slug));

  const gym = me.gyms.find((g) => g.gym_slug === slug && g.state === "active");
  if (me.is_platform_admin) {
    return { me, gym, role: (gym?.role ?? "admin") as GymRole };
  }
  if (!gym) notFound();
  if (!roles.includes(gym.role as GymRole)) forbidden();
  return { me, gym, role: gym.role as GymRole };
}

/** Display name: "Achieng Otieno", falling back to the username. */
export function displayName(me: Pick<Me, "first_name" | "last_name" | "username">): string {
  return [me.first_name, me.last_name].filter(Boolean).join(" ") || me.username;
}
