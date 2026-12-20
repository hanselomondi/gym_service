"use server";

import { refresh } from "next/cache";

import {
  type AddScheduleItemRequest,
  api,
  type ChangeScheduleItemRequest,
  type ClassTypeRequest,
} from "@/lib/api";
import type { Problem } from "@/lib/problem";

export type ActionResult = { ok: true } | { ok: false; problem: Problem };

const unknownAction: ActionResult = {
  ok: false,
  problem: { title: "Unknown action", status: 400 },
};

/** Adds a class or shift, once or every week. */
export async function addItem(slug: string, body: AddScheduleItemRequest): Promise<ActionResult> {
  const client = await api(slug);
  const { error } = await client.POST("/api/v1/schedule/", { body });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true };
}

/** Changes one class or shift, or it and every week after (`scope: "following"`). */
export async function changeItem(
  slug: string,
  id: string,
  body: ChangeScheduleItemRequest,
): Promise<ActionResult> {
  const client = await api(slug);
  const { error } = await client.PATCH("/api/v1/schedule/{id}/", {
    params: { path: { id } },
    body,
  });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true };
}

/** Cancels or reinstates one class or shift (from its `available_transitions`). */
export async function runItemTransition(
  slug: string,
  id: string,
  transition: string,
  reason = "",
): Promise<ActionResult> {
  if (!/^[a-z_]+$/.test(transition)) return unknownAction;
  const client = await api(slug);
  const { error } = await client.POST("/api/v1/schedule/{id}/transitions/{transition}/", {
    params: { path: { id, transition } },
    body: { reason },
  });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true };
}

/** Stops a weekly class or shift from this one on. */
export async function stopRepeating(slug: string, id: string): Promise<ActionResult> {
  const client = await api(slug);
  const { error } = await client.POST("/api/v1/schedule/{id}/stop-repeating/", {
    params: { path: { id } },
  });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true };
}

/** Adds a class type, or changes one when `id` is given. */
export async function saveClassType(
  slug: string,
  id: string | null,
  body: ClassTypeRequest,
): Promise<ActionResult> {
  const client = await api(slug);
  const { error } = id
    ? await client.PATCH("/api/v1/class-types/{id}/", { params: { path: { id } }, body })
    : await client.POST("/api/v1/class-types/", { body });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true };
}

/** Retires or reinstates a class type. */
export async function runClassTypeTransition(
  slug: string,
  id: string,
  transition: string,
): Promise<ActionResult> {
  if (!/^[a-z_]+$/.test(transition)) return unknownAction;
  const client = await api(slug);
  const { error } = await client.POST("/api/v1/class-types/{id}/transitions/{transition}/", {
    params: { path: { id, transition } },
    body: {},
  });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true };
}
