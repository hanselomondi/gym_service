"use server";

import { refresh } from "next/cache";

import { api } from "@/lib/api";
import type { components } from "@/lib/api-types";
import type { Problem } from "@/lib/problem";

/** Inventory actions for admins and the team. The API checks who may do what. */
type Result<T> = { ok: true; data: T } | { ok: false; problem: Problem };

function done<T>(data: T | undefined, error: unknown, { reload = true } = {}): Result<T> {
  if (error || data === undefined) return { ok: false, problem: error as Problem };
  if (reload) refresh();
  return { ok: true, data };
}

type EquipmentBody = components["schemas"]["EquipmentWriteRequest"];
type TransitionBody = components["schemas"]["EquipmentTransitionRequest"];
type StockBody = components["schemas"]["StockItemCreateRequest"];
type ReceivedBody = components["schemas"]["ReceivedRequest"];

export async function saveEquipment(slug: string, id: string | null, body: EquipmentBody) {
  const client = await api(slug);
  if (id) {
    const { data, error } = await client.PATCH("/api/v1/equipment/{id}/", {
      params: { path: { id } },
      body: {
        name: body.name,
        area: body.area,
        serial: body.serial,
        notes: body.notes,
        purchased_on: body.purchased_on,
        purchase_price_kes: body.purchase_price_kes,
      },
    });
    return done(data, error);
  }
  const { data, error } = await client.POST("/api/v1/equipment/", { body });
  return done(data, error);
}

/** Report a fault, put it back in service, or retire it (from `available_transitions`). */
export async function runEquipmentTransition(
  slug: string,
  id: string,
  transition: string,
  body: TransitionBody,
) {
  if (!/^[a-z_]+$/.test(transition)) {
    return { ok: false, problem: { title: "Unknown action", status: 400 } } as Result<never>;
  }
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/equipment/{id}/transitions/{transition}/", {
    params: { path: { id, transition } },
    body,
  });
  return done(data, error);
}

export async function saveStockItem(slug: string, id: string | null, body: StockBody) {
  const client = await api(slug);
  if (id) {
    const { data, error } = await client.PATCH("/api/v1/stock-items/{id}/", {
      params: { path: { id } },
      body: {
        name: body.name,
        unit: body.unit,
        reorder_level: body.reorder_level,
        is_active: body.is_active,
      },
    });
    return done(data, error);
  }
  const { data, error } = await client.POST("/api/v1/stock-items/", { body });
  return done(data, error);
}

export async function recordReceived(slug: string, id: string, body: ReceivedBody) {
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/stock-items/{id}/received/", {
    params: { path: { id } },
    body,
  });
  return done(data, error);
}

export async function recordUsed(
  slug: string,
  id: string,
  body: { quantity: number; note?: string },
) {
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/stock-items/{id}/used/", {
    params: { path: { id } },
    body,
  });
  return done(data, error);
}

export async function recordCounted(
  slug: string,
  id: string,
  body: { on_hand: number; note?: string },
) {
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/stock-items/{id}/counted/", {
    params: { path: { id } },
    body,
  });
  return done(data, error);
}

export async function stockHistory(slug: string, id: string) {
  const client = await api(slug);
  const { data, error } = await client.GET("/api/v1/stock-items/{id}/movements/", {
    params: { path: { id } },
  });
  return done(data, error, { reload: false });
}
